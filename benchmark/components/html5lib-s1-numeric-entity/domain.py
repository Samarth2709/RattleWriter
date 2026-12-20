"""The input domain of html5lib-s1-numeric-entity, as code. in_domain(data) is True for every input the benchmark may use."""
import re

MAX_BYTES = 1_000_000
MAX_DIGITS = 4_000
LINE = re.compile(r"d ([0-9]+)|x ([0-9A-Fa-f]+)")


def in_domain(data):
    if len(data) > MAX_BYTES:
        return False
    try:
        lines = data.decode("utf-8").split("\n")
    except UnicodeDecodeError:
        return False
    for line in lines:
        if not line:
            continue
        m = LINE.match(line)
        if not m:
            return False
        digits = m.group(1) or m.group(2)
        if len(digits) > MAX_DIGITS or int(digits, 10 if m.group(1) else 16) >= 1 << 63:
            return False
    return True
