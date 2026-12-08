"""Listings in the 바이트코드.md 3.1 format (the same format as 손컴파일/목록.md)."""

from .verify import KINDS, target
from .encode import COLON_NAMES


def fmt_const(v):
    if isinstance(v, str):
        return "'" + v.replace('\n', '\\n') + "'"
    if v is True or v is False:
        return 'true' if v else 'false'
    if isinstance(v, float):
        return '%.14g' % v
    return repr(v)


def count_text(x, what):
    return '끝까지' if x == 0 else f'{x - 1}{what}'


def module_header(mod):
    head = f'모듈 {mod.file}  칸: ' + (', '.join(f'M{i} {s}' for i, s in enumerate(mod.slot_names)) or '없음')
    if mod.imports:
        head += '  /  가져온 칸: ' + ', '.join(f'I{i} {e.label}' for i, e in enumerate(mod.imports))
    head += '  /  심볼: ' + (', '.join(mod.symbols) or '없음')
    return head


def operand(proto, op, kind, v):
    if kind in ('r', 'n'):
        return str(v)
    if kind == 'j':                     # JMP: signed sJ; loop instructions: Bx with a fixed direction
        return f'{v:+d}' if op == 'JMP' else str(v)
    if kind == 's':
        return f"'{proto.module.symbols[v]}'"
    return {'k': 'K', 'u': 'U', 'm': 'M', 'i': 'I', 'f': 'F', 'p': 'P', 'c': 'C'}[kind] + str(v)


def comment(proto, idx, ins):
    op = ins[0]
    kinds = KINDS[op]
    notes = []
    for kind, v in zip(kinds, ins[1:]):
        if kind == 'k':
            notes.append(fmt_const(proto.consts[v]))
        elif kind == 'm':
            notes.append(proto.module.slot_names[v])
        elif kind == 'i':
            notes.append(proto.module.imports[v].label)
        elif kind == 'f':
            notes.append(f"'{proto.fields[v]}'")
        elif kind == 'p':
            notes.append(proto.protos[v].display)
        elif kind == 'c':
            notes.append(proto.classes[v].name)
        elif kind == 'u':
            d = proto.upvals[v]
            notes.append('정의된 클래스' if d[0] == 'class' else d[2])
        elif kind == 'j':
            notes.append(f'→ {target(op, idx, v) + 1}')
    d = proto.diag[idx]
    if op in ('CHKINIT', 'LOCK', 'CHKCONST') and d is not None:
        notes.append(("class '" if d.cls else "'") + d.name + "'")
    if op == 'GETCOLON':
        notes.append(f"'{COLON_NAMES[ins[3]]}'")
    if op == 'DICTADD' and ins[4]:
        notes.append(fmt_const(proto.consts[ins[2]]))
    if op == 'CALL':
        notes.append(f'인자 {count_text(ins[2], "개")}, 받는 값 {count_text(ins[3], "개")}')
    elif op == 'CALLM':
        notes.append(f'self 칸과 인자 {count_text(ins[2], "칸")}, 받는 값 {count_text(ins[3], "개")}')
    elif op == 'RETURN':
        notes.append(f'값 {count_text(ins[2], "개")}')
    return '; ' + ', '.join(notes) if notes else ''


def proto_listing(p, out):
    params = f'{p.nparams}' + (' + 나머지' if p.rest else '') + (' (self 포함)' if p.is_method else '')
    out.append(f'{p.module.file} {p.display}  매개변수 {params}, 레지스터 {p.nregs}, 상수 {len(p.consts)}, '
               f'업밸류 {len(p.upvals)}')
    if p.consts:
        out.append('    상수: ' + ', '.join(f'K{i} {fmt_const(c)}' for i, c in enumerate(p.consts)))
    if p.upvals:
        parts = []
        for i, (kind, k, name) in enumerate(p.upvals):
            if kind == 'class':
                parts.append(f'U{i} 정의된 클래스')
            elif kind == 'reg':
                parts.append(f'U{i} 바깥 레지스터 {k} ({name})')
            else:
                parts.append(f'U{i} 바깥 업밸류 {k} ({name})')
        out.append('    업밸류: ' + ', '.join(parts))
    if p.fields:
        out.append('    필드 자리: ' + ', '.join(f"F{i} '{f}'" for i, f in enumerate(p.fields)))
    if p.protos:
        out.append('    안쪽 원형: ' + ', '.join(f'P{i} {c.display}' for i, c in enumerate(p.protos)))
    for i, cd in enumerate(p.classes):
        fl = ', '.join(n + ('=' if d else '') for n, d in cd.fields) or '없음'
        ml = ', '.join(f'{m} P{pi}' for m, pi in cd.methods) or '없음'
        dp = ', '.join(f'P{i}' for i in cd.default_protos) or '없음'
        par = '부모 R(A+1)' if cd.has_parent else '부모 없음'
        known = ''                              # (a class read from a .sfc carries no info: the file has no
        if cd.info is not None:                 # such flag, 바이트코드.md 5.4)
            known = ', 조상 확정' if cd.info.fully_known() else ', 조상 실행 때'
        out.append(f'    클래스 설명: C{i} {cd.name} — {par}, 자기 필드 {fl}, 메서드 {ml}, 기본값 함수 {dp}{known}')
    for idx, ins in enumerate(p.code):
        ops = ' '.join((f'K{v}' if ins[4] else str(v)) if k == '?' else operand(p, ins[0], k, v)
                       for k, v in zip(KINDS[ins[0]], ins[1:]))
        ln = f'[{p.lines[idx]}]'
        out.append(f'  {idx + 1:>3}  {ln:<5} {ins[0]:<10} {ops:<13} {comment(p, idx, ins)}'.rstrip())
    out.append('')
    for child in p.protos:
        proto_listing(child, out)


def module_listing(mod):
    out = [module_header(mod), '']
    proto_listing(mod.proto, out)
    return '\n'.join(out)
