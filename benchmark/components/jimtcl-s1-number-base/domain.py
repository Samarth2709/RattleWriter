"""The input domain of jimtcl-s1-number-base, as code. in_domain(data) is True for every input the benchmark may use."""
import re

LIMIT = 4_000_000
LINES = re.compile(rb"(?:(?:[0-9a-f]{2})*\n)*")


def in_domain(data):
    return len(data) <= LIMIT and LINES.fullmatch(data) is not None
