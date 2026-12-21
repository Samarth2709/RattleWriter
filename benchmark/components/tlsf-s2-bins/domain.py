"""The input domain of tlsf-s2-bins, as code. in_domain(data) is True for every input the benchmark may use."""
import re

UINT = re.compile(rb"0|[1-9][0-9]*")
U64_MAX = (1 << 64) - 1
FL_CEIL = 1 << 39
MAX_SIZE = (1 << 38) - 8
MAX_ALIGN = 1 << 38
MAX_NODES = 4096


def _uint(tok, lo, hi):
    if len(tok) > 20 or UINT.fullmatch(tok) is None:
        return None
    v = int(tok)
    return v if lo <= v <= hi else None


def in_domain(data):
    if len(data) > 100_000:
        return False
    ins_count = 0
    dump_count = 0
    for line in data.split(b"\n"):
        if not line:
            continue
        parts = line.split(b" ")
        cmd = parts[0]
        if cmd == b"reset":
            if len(parts) != 1:
                return False
        elif cmd == b"dump":
            if len(parts) != 1:
                return False
            dump_count += 1
        elif cmd == b"ins":
            if len(parts) != 4:
                return False
            nid = _uint(parts[1], 0, MAX_NODES - 1)
            sz = _uint(parts[2], 24, FL_CEIL - 8)
            flg = _uint(parts[3], 0, 3)
            if nid is None or sz is None or flg is None or (sz & 7) != 0:
                return False
            ins_count += 1
        elif cmd == b"rem":
            if len(parts) != 2 or _uint(parts[1], 0, MAX_NODES - 1) is None:
                return False
        elif cmd == b"take":
            if len(parts) != 2 or _uint(parts[1], 0, U64_MAX) is None:
                return False
        elif cmd == b"adj":
            if len(parts) != 3:
                return False
            sz = _uint(parts[1], 0, U64_MAX)
            al = _uint(parts[2], 1, MAX_ALIGN)
            if sz is None or al is None or (al & (al - 1)) != 0:
                return False
        elif cmd == b"rnd":
            if len(parts) != 2:
                return False
            sz = _uint(parts[1], 8, MAX_SIZE)
            if sz is None or (sz & 7) != 0:
                return False
        elif cmd == b"flr":
            if len(parts) != 2 or _uint(parts[1], 1, FL_CEIL - 1) is None:
                return False
        else:
            return False
    if dump_count > 500 or (ins_count + 1) * dump_count > 200_000:
        return False
    return True
