"""The input domain of jmespath-s1-comparator, as code. in_domain(data) is True for every input the benchmark may use."""
import json

MAX_BYTES = 2_000_000
MAX_DEPTH = 500
INT_MIN, INT_MAX = -(1 << 63), (1 << 63) - 1
OPS = frozenset(("eq", "ne", "lt", "gt", "lte", "gte"))


class OutOfDomain(Exception):
    pass


def _refuse(text):
    raise OutOfDomain


def _integer(text):
    if len(text) > 20 or not INT_MIN <= int(text) <= INT_MAX:
        raise OutOfDomain
    return int(text)


def _depth(text):
    """The deepest nesting of brackets outside strings."""
    depth = deepest = i = 0
    while i < len(text):
        c = text[i]
        if c == '"':
            i += 1
            while i < len(text) and text[i] != '"':
                i += 2 if text[i] == "\\" else 1
        elif c in "[{":
            depth += 1
            deepest = max(deepest, depth)
        elif c in "]}":
            depth -= 1
        i += 1
    return deepest


def _load(text):
    """The JSON value of `text`; raises ValueError when it is not JSON and OutOfDomain when it is not allowed."""
    if _depth(text) > MAX_DEPTH:
        raise OutOfDomain
    value = json.loads(text, parse_float=_refuse, parse_constant=_refuse, parse_int=_integer)
    todo = [value]
    while todo:
        v = todo.pop()
        if isinstance(v, str):
            if any("\ud800" <= c <= "\udfff" for c in v):
                raise OutOfDomain
        elif isinstance(v, list):
            todo.extend(v)
        elif isinstance(v, dict):
            todo.extend(v)
            todo.extend(v.values())
    return value


def in_domain(data):
    if len(data) > MAX_BYTES:
        return False
    try:
        for line in data.decode("utf-8").split("\n"):
            if line:
                fields = line.split("\t")
                if len(fields) != 3 or fields[0] not in OPS:
                    return False
                _load(fields[1])
                _load(fields[2])
    except (ValueError, OutOfDomain):
        return False
    return True
