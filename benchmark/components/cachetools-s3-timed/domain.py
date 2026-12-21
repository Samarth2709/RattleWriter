"""The input domain of cachetools-s3-timed, as code. in_domain(data) is True for every input the benchmark may use."""
import re

NUMBER = re.compile(r"0|-?[1-9][0-9]*")
BOUND = 1 << 60
TICK_BOUND = 1 << 45
SIZED_MAX = 1 << 62
TIMER_MODES = {"manual", "auto"}
SIZE_MODES = {"unsized", "sized", "subsized", "subdefault"}
MISSING_MODES = {"raise", "store", "nostore"}
TTU_MODES = {"val", "key", "abs", "kval"}
WALK_MODES = {"read", "add", "clear", "del", "tick"}
MAX_INSERTS = 50_000
MAX_WORK = 500_000


def bounded(text, lo, hi):
    if NUMBER.fullmatch(text) is None:
        return False
    n = int(text)
    return lo <= n <= hi


def num60(text):
    return bounded(text, -BOUND, BOUND)


def value(text):
    parts = text.split("/")
    return (len(parts) == 3 and num60(parts[0])
            and bounded(parts[1], -SIZED_MAX, SIZED_MAX) and num60(parts[2]))


def in_domain(data):
    if len(data) > 100_000:
        return False
    try:
        lines = data.decode("ascii").split("\n")
    except UnicodeDecodeError:
        return False
    inserts = 0
    whole = 0
    walk_adds = 0
    freezes = 0
    for line in lines:
        if not line:
            continue
        parts = line.split(" ")
        op = parts[0]
        n = len(parts)
        if op == "new":
            if n != 7:
                return False
            kind, ms, param, tmode, smode, mmode = parts[1:]
            if kind not in ("ttl", "tlru") or tmode not in TIMER_MODES:
                return False
            if smode not in SIZE_MODES or mmode not in MISSING_MODES:
                return False
            if not bounded(ms, -BOUND, SIZED_MAX - 1):
                return False
            if kind == "ttl":
                if not num60(param):
                    return False
            elif param not in TTU_MODES:
                return False
        elif op == "tick":
            if n != 2 or not bounded(parts[1], -TICK_BOUND, TICK_BOUND):
                return False
        elif op in ("clock", "expireat"):
            if n != 2 or not num60(parts[1]):
                return False
        elif op == "freeze":
            if n != 1:
                return False
            freezes += 1
            if freezes > 100:
                return False
        elif op in ("unfreeze", "now", "popitem", "len", "currsize", "clear", "ttl", "expire", "swap", "raw", "summary"):
            if n != 1:
                return False
        elif op in ("copy", "dcopy", "dup", "ddup", "state", "drain"):
            if n != 1:
                return False
            whole += 10 if op in ("dcopy", "ddup") else 1
        elif op in ("set", "getd", "popd", "setdefault"):
            if n != 3 or not num60(parts[1]) or not value(parts[2]):
                return False
            if op in ("set", "setdefault"):
                inserts += 1
        elif op == "fill":
            if n != 4 or not num60(parts[1]) or not bounded(parts[2], 0, MAX_INSERTS) or not value(parts[3]):
                return False
            start, count = int(parts[1]), int(parts[2])
            if start + count > BOUND:
                return False
            inserts += count
        elif op in ("get", "get1", "del", "pop", "popn", "setdefault1", "has"):
            if n != 2 or not num60(parts[1]):
                return False
            if op in ("get", "setdefault1"):
                inserts += 1
        elif op == "sizeof":
            if n != 2 or not value(parts[1]):
                return False
        elif op == "ttu":
            if n != 4 or not num60(parts[1]) or not value(parts[2]) or not num60(parts[3]):
                return False
        elif op == "walk":
            if n != 2 or parts[1] not in WALK_MODES:
                return False
            whole += 1
            if parts[1] == "add":
                walk_adds += 1
                if walk_adds > 5:
                    return False
        else:
            return False
        if inserts > MAX_INSERTS:
            return False
    return inserts * whole <= MAX_WORK
