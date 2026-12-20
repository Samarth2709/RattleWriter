"""The input domain of sortedcontainers-s2-index, as code. in_domain(data) is True for every input the benchmark may use."""
import re

NUMBER = re.compile(r"0|-?[1-9][0-9]{0,18}")
SUBLISTS = re.compile(r"\[(?:-?[0-9]+(?:[,|]-?[0-9]+)*)?\]")
VALUE = (-(1 << 63), (1 << 63) - 1)
POSITION = (-(1 << 62), 1 << 62)
PLACE = (0, 1 << 62)
LOAD = (4, (1 << 62) - 1)
ARGS = {"add": [VALUE], "at": [POSITION], "loc": [PLACE, PLACE], "del": [POSITION], "delat": [PLACE, PLACE], "dump": []}
MAX_BYTES = 600_000
MAX_WORK = 3_000_000


def number(text, limits):
    return NUMBER.fullmatch(text) is not None and limits[0] <= int(text) <= limits[1]


def sublists(text, load):
    """The number of values in a valid layout like [1,2,3|4,5,6,7], or None."""
    if SUBLISTS.fullmatch(text) is None:
        return None
    if text == "[]":
        return 0
    flat = re.split(r"[,|]", text[1:-1])
    if not all(number(v, VALUE) for v in flat):
        return None
    values = [int(v) for v in flat]
    if any(a > b for a, b in zip(values, values[1:])):
        return None
    sizes = [sub.count(",") + 1 for sub in text.split("|")]
    if max(sizes) > 2 * load or any(size < load // 2 for size in sizes[:-1]):
        return None
    return len(values)


def in_domain(data):
    if len(data) > MAX_BYTES:
        return False
    try:
        lines = data.decode("ascii").split("\n")
    except UnicodeDecodeError:
        return False
    load, size, work = 1000, 0, 0  # size: at least the number of values held
    for line in lines:
        if not line:
            continue
        op, *args = line.split(" ")
        if op == "new":
            if len(args) != 2 or not number(args[0], LOAD):
                return False
            load, size = int(args[0]), sublists(args[1], int(args[0]))
            if size is None:
                return False
        elif op not in ARGS or len(args) != len(ARGS[op]) or not all(map(number, args, ARGS[op])):
            return False
        size += op == "add"
        work += 1 + (size if op in ("new", "dump") else size // (load // 2))
    return work <= MAX_WORK
