"""The input domain of cachetools-s2-lfu, as code. in_domain(data) is True for every input the benchmark may use."""
import re

ARGS = {"set": 2, "get": 1, "getd": 2, "del": 1, "pop": 1, "popd": 2, "popitem": 0, "setdefault": 2,
        "has": 1, "len": 0, "clear": 0, "copy": 0, "state": 0, "drain": 0}
NUMBER = re.compile(r"0|-?[1-9][0-9]*")
LIMIT = 1 << 63
ADD = {"set", "setdefault"}           # lines that can store one more item
WHOLE = {"state", "drain", "copy"}    # lines that visit every stored item
WORK = 1_000_000


def number(text):
    return NUMBER.fullmatch(text) is not None and -LIMIT <= int(text) < LIMIT


def in_domain(data):
    if len(data) > 100_000:
        return False
    try:
        lines = data.decode("ascii").split("\n")
    except UnicodeDecodeError:
        return False
    head = lines[0].split(" ")
    if head[0] != "new" or len(head) not in (2, 3) or not number(head[1]) or (len(head) == 3 and head[2] != "sized"):
        return False
    add = whole = 0
    for line in lines[1:]:
        if not line:
            continue
        op, *args = line.split(" ")
        if ARGS.get(op) != len(args) or not all(map(number, args)):
            return False
        add += op in ADD
        whole += op in WHOLE
    if add * whole > WORK:
        return False
    # In a sized cache the total plus one more size must fit in signed 64 bits.
    return len(head) == 2 or int(head[1]) < LIMIT // 2
