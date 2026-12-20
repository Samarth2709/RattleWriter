"""The input domain of sortedcontainers-s1-build-index, as code. in_domain(data) is True for every input the benchmark may use."""
import re

LINE = re.compile(r"[1-9][0-9]*(?: [1-9][0-9]*)*")


def in_domain(data):
    if len(data) > 600_000:
        return False
    try:
        lines = data.decode("ascii").split("\n")
    except UnicodeDecodeError:
        return False
    for line in lines:
        if not line:
            continue
        if LINE.fullmatch(line) is None or max(map(len, line.split(" "))) > 19:
            return False
        if sum(map(int, line.split(" "))) >= 1 << 63:
            return False
    return True
