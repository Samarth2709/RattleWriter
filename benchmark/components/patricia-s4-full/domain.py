"""The input domain of patricia-s4-full: in_domain(data) says whether an input is a fair test."""
import re

MAX_INPUT = 2_000_000
MAX_LINKS = 3_000
MAX_WORK = 20_000_000
# M a map slot or a set slot, K a key in hex, V a value, N a small number; * any number of repetitions of what follows.
FIELDS = {
    b"new": b"M", b"collect": b"M*KV", b"extend": b"M*KV", b"insert": b"MKV", b"remove": b"MK", b"get": b"MK", b"put": b"MKV", b"has": b"MK",
    b"len": b"M", b"clear": b"M", b"clone": b"MM", b"split": b"MKM", b"lcp": b"MK", b"longest": b"MK", b"putlongest": b"MKV",
    b"iter": b"M", b"itermut": b"MV", b"keys": b"M", b"values": b"M", b"valuesmut": b"MV", b"into": b"MN", b"prefix": b"MK",
    b"putprefix": b"MKV", b"prefixes": b"MK", b"prefixvalues": b"MK", b"owned": b"MK", b"dump": b"M", b"debug": b"M",
    b"snew": b"M", b"scollect": b"M*K", b"sextend": b"M*K", b"sinsert": b"MK", b"sremove": b"MK", b"shas": b"MK", b"slen": b"M", b"sclear": b"M",
    b"sclone": b"MM", b"ssplit": b"MKM", b"slcp": b"MK", b"slongest": b"MK", b"siter": b"M", b"sprefix": b"MK", b"sinto": b"MN", b"sdump": b"M",
    b"sdebug": b"M",
}
FORM = {
    ord("M"): re.compile(rb"[0-7]\Z"), ord("K"): re.compile(rb"(?:-|(?:[0-9a-f]{2})+)\Z"),
    ord("V"): re.compile(rb"(?:0|-?[1-9][0-9]{0,18})\Z"), ord("N"): re.compile(rb"(?:0|[1-9][0-9]{0,8})\Z"),
}
ADDS = {b"insert", b"collect", b"extend", b"split", b"sinsert", b"scollect", b"sextend", b"ssplit"}
SHOWS = {b"iter", b"itermut", b"keys", b"values", b"valuesmut", b"into", b"prefix", b"putprefix", b"dump", b"debug", b"clone", b"split", b"siter", b"sprefix",
         b"sinto", b"sdump", b"sdebug", b"sclone", b"ssplit"}


def shared(a, b):
    """Length of the common prefix of two byte strings."""
    lo, hi = 0, min(len(a), len(b))
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if a[lo:mid] == b[lo:mid]:
            lo = mid
        else:
            hi = mid - 1
    return lo


def links(keys, kind):
    """An upper bound on the links (first child, next sibling) from the root to any node, as the README defines it."""
    keys = sorted(set(keys))
    cut = [0]
    for a, b in zip(keys, keys[1:]):
        n = shared(a, b)
        while kind == b"str" and n < len(b) and b[n] & 0xC0 == 0x80:
            n -= 1
        cut.append(n)
    cut.append(0)
    cost = [len(k) // 126 + 2 for k in keys]
    stack, total = [], 0  # places where the current key branches off, with the number of smaller branches
    for i in range(1, len(keys)):
        while stack and stack[-1][0] > cut[i]:
            total -= stack.pop()[1]
        if not stack or stack[-1][0] < cut[i]:
            stack.append([cut[i], 1])
            total += 1
        stack[-1][1] += 1
        total += 1
        cost[i] += total
    stack = []  # places where a larger key branches off
    for i in range(len(keys) - 2, -1, -1):
        while stack and stack[-1] > cut[i + 1]:
            stack.pop()
        if not stack or stack[-1] < cut[i + 1]:
            stack.append(cut[i + 1])
        cost[i] += len(stack)
    return max(cost, default=0)


def in_domain(data):
    if len(data) > MAX_INPUT:
        return False
    lines = (data[:-1] if data.endswith(b"\n") else data).split(b"\n")
    kind = lines[0]
    if kind not in (b"bytes", b"str"):
        return False
    keys, splits, operations = [], 0, 0
    size = {}  # an upper bound on what it takes to print a slot
    work = 0
    for line in lines[1:]:
        op, *f = line.split(b" ")
        form = FIELDS.get(op)
        if form is None or (kind == b"str" and op in (b"debug", b"sdebug")):
            return False
        if b"*" in form:
            unit = form[2:]
            if len(f) < 1 or (len(f) - 1) % len(unit):
                return False
            form = b"M" + unit * ((len(f) - 1) // len(unit))
        if len(form) != len(f):
            return False
        slot = (op[:1] == b"s" and op != b"split", f[0])
        for c, x in zip(form, f):
            if not FORM[c].match(x):
                return False
            if c == ord("V") and not -(1 << 63) <= int(x) < 1 << 63:
                return False
            if c == ord("K"):
                key = b"" if x == b"-" else bytes.fromhex(x.decode("ascii"))
                if kind == b"str":
                    try:
                        key.decode("utf-8")
                    except UnicodeDecodeError:
                        return False
                work += 10 + len(key)
                operations += 1
                if op in ADDS:
                    keys.append(key)
                    size[slot] = size.get(slot, 0) + 40 + 2 * len(key)
        work += 10
        if op in SHOWS:
            work += size.get(slot, 0)
        if op in (b"split", b"ssplit"):
            splits += 1
        if op in (b"split", b"ssplit", b"clone", b"sclone"):
            other = (slot[0], f[-1])
            size[other] = max(size.get(other, 0), size.get(slot, 0))
        if work > MAX_WORK:
            return False
    most = links(keys, kind) + 3 * splits
    return most <= MAX_LINKS and work + operations * most <= MAX_WORK
