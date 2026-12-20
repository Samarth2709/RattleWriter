"""The input domain of tlsf-s1-search, as code. in_domain(data) is True for every input the benchmark may use."""
import re

UINT = re.compile(rb"0|[1-9][0-9]*")
MAX_U32 = (1 << 32) - 1


def _u32(tok, lo, hi):
    return len(tok) <= 10 and UINT.fullmatch(tok) is not None and lo <= int(tok) <= hi


def in_domain(data):
    if len(data) > 100_000:
        return False
    for line in data.split(b"\n"):
        if not line:
            continue
        parts = line.split(b" ")
        cmd = parts[0]
        if cmd == b"clear":
            if len(parts) != 1:
                return False
        elif cmd == b"set":
            if len(parts) != 3 or not (_u32(parts[1], 0, 31) and _u32(parts[2], 0, MAX_U32)):
                return False
        elif cmd == b"find":
            if len(parts) != 3 or not (_u32(parts[1], 0, 31) and _u32(parts[2], 0, 31)):
                return False
        elif cmd == b"ffs":
            if len(parts) != 2 or not _u32(parts[1], 1, MAX_U32):
                return False
        else:
            return False
    return True
