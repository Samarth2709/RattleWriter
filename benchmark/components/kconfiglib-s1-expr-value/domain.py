"""The input domain of kconfiglib-s1-expr-value, as code. in_domain(data) is True for every input the benchmark may use."""
import re

NAME = re.compile(r"[A-Za-z0-9_]{1,40}")
TEXT = re.compile("[\t -~→漢！😀]{0,2000}")
BASES = {"unknown": 0, "bool": None, "tristate": None, "string": 0, "int": 10, "hex": 16}
RELATIONS = {"=", "!=", "<", "<=", ">", ">="}
MAX_DEPTH = 1000


def small_number(text, base):
    """False when `text` is a number of magnitude 2^62 or more."""
    try:
        return base is None or abs(int(text, base)) < 1 << 62
    except ValueError:
        return True


def expression(tokens, names):
    stack = []  # (depth, is a plain symbol)
    for t in reversed(tokens):
        if t == "!":
            if not stack:
                return False
            stack.append((stack.pop()[0] + 1, False))
        elif t in ("&", "|") or t in RELATIONS:
            if len(stack) < 2:
                return False
            a, b = stack.pop(), stack.pop()
            if t in RELATIONS and not (a[1] and b[1]):
                return False
            stack.append((max(a[0], b[0]) + 1, False))
        elif t in names:
            stack.append((1, True))
        else:
            return False
        if stack[-1][0] > MAX_DEPTH:
            return False
    return len(stack) == 1


def in_domain(data):
    if len(data) > 200_000:
        return False
    try:
        lines = data.decode("utf-8").split("\n")
    except UnicodeDecodeError:
        return False
    names = set()
    for line in lines:
        parts = line.split(" ")
        if line == "":
            continue
        if parts[0] == "sym":
            if len(parts) < 4:
                return False
            _, name, type_, value = line.split(" ", 3)
            if not NAME.fullmatch(name) or type_ not in BASES or not TEXT.fullmatch(value) or not small_number(value, BASES[type_]):
                return False
            if type_ == "bool" and value not in ("n", "y") or type_ == "tristate" and value not in ("n", "m", "y"):
                return False
            names.add(name)
        elif parts[0] == "eval":
            if "" in parts or not expression(parts[1:], names):
                return False
        else:
            return False
    return True
