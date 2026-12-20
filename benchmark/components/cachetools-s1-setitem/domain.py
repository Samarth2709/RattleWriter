"""The input domain of cachetools-s1-setitem, as code. in_domain(data) is True for every input the benchmark may use."""
import re

NUMBER = re.compile(r"0|-?[1-9][0-9]*")
LIMIT = 1 << 63
SIZED_MAX = 1 << 62
MODES = {"unsized", "sized", "subsized", "subdefault"}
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
    states = 0
    for line in lines:
        if not line:
            continue
        parts = line.split(" ")
        op = parts[0]
        n = len(parts)
        if op == "new":
            if n not in (2, 3) or not number(parts[1]):
                return False
            mode = parts[2] if n == 3 else "unsized"
            if mode not in MODES:
                return False
            if mode in ("sized", "subsized") and int(parts[1]) >= SIZED_MAX:
                return False
        elif op == "set":
            if n != 3 or not number(parts[1]) or not value(parts[2]):
                return False
            inserts += 1
        elif op == "fill":
            if n != 4 or not number(parts[1]) or not number(parts[2]) or not value(parts[3]):
                return False
            start, count = int(parts[1]), int(parts[2])
            if count < 0 or count > MAX_INSERTS or start + count > LIMIT:
                return False
            inserts += count
        elif op in ("get", "del", "has"):
            if n != 2 or not number(parts[1]):
                return False
        elif op == "sizeof":
            if n != 2 or not value(parts[1]):
                return False
        elif op in ("len", "summary"):
            if n != 1:
                return False
        elif op == "state":
            if n != 1:
                return False
            states += 1
        else:
            return False
        if inserts > MAX_INSERTS:
            return False
    return inserts * states <= MAX_WORK
