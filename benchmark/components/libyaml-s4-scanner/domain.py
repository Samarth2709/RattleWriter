"""The input domain of libyaml-s4-scanner, as code. in_domain(data) is True for every input the benchmark may use."""
import re

HEADER = re.compile(rb"[0-3] (?:0|[1-9][0-9]{0,4}) (?:0|[1-9][0-9]{0,4}) (0|[1-9][0-9]{0,4})\n")
MAX_INPUT = 1_000_000     # bytes of the whole input
MAX_STREAMS = 5_000
MAX_DEPTH = 10_000
MAX_WORK = 100_000_000    # depth limit times bytes: the scanner looks at every open level for every token


def in_domain(data):
    m = HEADER.match(data)
    if not m or len(data) > MAX_INPUT:
        return False
    depth = int(m.group(1))
    return depth <= MAX_DEPTH and depth * len(data) <= MAX_WORK and data.count(b"\x1e", m.end()) < MAX_STREAMS
