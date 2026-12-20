"""The input domain of tlsf-s1-mapping, as code. in_domain(data) is True for every input the benchmark may use."""
import re

NUMBER = re.compile(rb"[1-9][0-9]*")


def in_domain(data):
    if len(data) > 100_000:
        return False
    return all(not line or (len(line) <= 12 and NUMBER.fullmatch(line) is not None and int(line) < 1 << 39)
               for line in data.split(b"\n"))
