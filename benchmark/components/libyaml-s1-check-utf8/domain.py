"""The input domain of libyaml-s1-check-utf8, as code. in_domain(data) is True for every input the benchmark may use."""
import re

LINE = re.compile(rb"(check|prefixes) (-|(?:[0-9a-f]{2})+)")
MAX_INPUT = 1_000_000     # bytes of the whole input
MAX_PREFIXES = 2_000      # bytes in the string of one `prefixes` line
MAX_STEPS = 50_000_000    # sum over all `prefixes` lines of the square of the string's length


def in_domain(data):
    if len(data) > MAX_INPUT:
        return False
    steps = 0
    for line in data.split(b"\n"):
        if not line:
            continue
        m = LINE.fullmatch(line)
        if not m:
            return False
        if m.group(1) == b"prefixes":
            n = len(m.group(2)) // 2
            if n > MAX_PREFIXES:
                return False
            steps += n * n
    return steps <= MAX_STEPS
