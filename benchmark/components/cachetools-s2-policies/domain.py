"""The input domain of cachetools-s2-policies, as code. in_domain(data) is True for every input the benchmark may use."""
import re

NUMBER = re.compile(r"0|-?[1-9][0-9]*")
LIMIT = 1 << 63
SIZED_MAX = 1 << 62
KINDS = {"base", "fifo", "lru", "rr"}
SIZE_MODES = {"unsized", "sized", "subsized", "subdefault"}
MISSING_MODES = {"raise", "store", "nostore"}
CHOICE_MODES = {"first", "last", "mid", "min", "max", "bad", "default"}
MAX_INSERTS = 50_000
MAX_WORK = 500_000


def number(text):
    return NUMBER.fullmatch(text) is not None and -LIMIT <= int(text) < LIMIT


def value(text):
    parts = text.split("/")
    return len(parts) == 2 and number(parts[0]) and number(parts[1])


def in_domain(data):
    if len(data) > 100_000:
        return False
    try:
        lines = data.decode("ascii").split("\n")
    except UnicodeDecodeError:
        return False
    inserts = 0
    whole = 0
    for line in lines:
        if not line:
            continue
        parts = line.split(" ")
        op = parts[0]
        n = len(parts)
        if op == "new":
            if n < 5:
                return False
            kind = parts[1]
            if kind not in KINDS or not number(parts[2]):
                return False
            maxsize = int(parts[2])
            size_mode, missing_mode = parts[3], parts[4]
            if size_mode not in SIZE_MODES or missing_mode not in MISSING_MODES:
                return False
            if kind == "rr":
                if n != 6 or parts[5] not in CHOICE_MODES:
                    return False
                if parts[5] == "default" and (size_mode != "unsized" or maxsize > 1):
                    return False
            elif n != 5:
                return False
            if size_mode in ("sized", "subsized") and maxsize >= SIZED_MAX:
                return False
        elif op in ("set", "getd", "popd", "setdefault"):
            if n != 3 or not number(parts[1]) or not value(parts[2]):
                return False
            if op in ("set", "setdefault"):
                inserts += 1
        elif op == "fill":
            if n != 4 or not number(parts[1]) or not number(parts[2]) or not value(parts[3]):
                return False
            start, count = int(parts[1]), int(parts[2])
            if count < 0 or count > MAX_INSERTS or start + count > LIMIT:
                return False
            inserts += count
        elif op in ("get", "get1", "del", "pop", "popn", "setdefault1", "has"):
            if n != 2 or not number(parts[1]):
                return False
            if op in ("get", "setdefault1"):
                inserts += 1
        elif op == "sizeof":
            if n != 2 or not value(parts[1]):
                return False
        elif op == "walk":
            if n != 2 or not number(parts[1]):
                return False
            whole += 1
        elif op in ("popitem", "len", "clear", "choice", "swap", "summary"):
            if n != 1:
                return False
        elif op in ("copy", "dup", "state", "drain"):
            if n != 1:
                return False
            whole += 1
        else:
            return False
        if inserts > MAX_INSERTS:
            return False
    return inserts * whole <= MAX_WORK
