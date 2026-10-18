"""Recover literal return tables; reject functions, calls and control flow."""
from __future__ import annotations

from v5_server.tools.static_protocol import static_vm as vm
from tools.research.current_client_static import _parse_dump_with_nested, BytecodeLimits


def read_constant_return(asset_name: str, raw: bytes):
    limits = BytecodeLimits()
    dump = _parse_dump_with_nested(asset_name, raw, limits)
    if len(dump.prototypes) != 1:
        raise ValueError("constant configuration requires one prototype")
    proto = dump.prototypes[0]
    if proto.upvalue_count:
        raise ValueError("configuration upvalues unsupported")
    ctx = vm._AnalysisContext(asset_name, limits, vm._AnalysisBudget(limits.max_static_nodes_per_asset, limits.max_static_table_entries_per_asset))
    registers = [None] * proto.framesize
    def reg(index):
        if type(index) is not int or not 0 <= index < len(registers):
            raise ValueError("configuration register outside frame")
        return registers[index]
    def put(index, value):
        reg(index)
        registers[index] = value
    for position, i in enumerate(proto.instructions):
        op,a,b,c,d,off = i.opcode,i.a,i.b,i.c,i.d,i.byte_offset
        if op == "TDUP":put(a,vm._constant_table(proto,d,ctx,off))
        elif op == "TNEW":put(a,ctx.new_table("configuration",off))
        elif op == "KSTR":put(a,vm._source_string(proto,d,asset_name,off))
        elif op == "KSHORT":put(a,d-65536 if d & 32768 else d)
        elif op == "KNUM":
            if d >= len(proto.number_constants):raise ValueError("configuration numeric constant")
            put(a,proto.number_constants[d].value)
        elif op == "KPRI":
            if d not in (0,1,2):raise ValueError("configuration primitive")
            put(a,(None,False,True)[d])
        elif op == "MOV":put(a,reg(c))
        elif op in ("TSETS","TSETB","TSETV"):
            table=reg(b)
            if not isinstance(table,vm.StaticTable):raise ValueError("configuration target not literal table")
            key=vm._source_string(proto,c,asset_name,off) if op=="TSETS" else c if op=="TSETB" else reg(c)
            table.set(key,reg(a),offset=off)
        elif op == "RET1":
            if position != len(proto.instructions)-1 or not isinstance(reg(a),vm.StaticTable):
                raise ValueError("configuration return not terminal literal table")
            return reg(a)
        else:
            raise ValueError(f"configuration unsupported opcode {op} at {off}")
    raise ValueError("configuration missing terminal return")


def plain(value):
    if isinstance(value,vm.StaticTable):
        keys=set(value.entries)
        if keys and keys==set(range(1,len(keys)+1)):
            return [plain(value.entries[i]) for i in range(1,len(keys)+1)]
        return {str(k):plain(v) for k,v in value.entries.items()}
    return value
