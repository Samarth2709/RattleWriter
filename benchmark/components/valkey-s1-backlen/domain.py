"""The input domain of valkey-s1-backlen, as code. in_domain(data) is True for every input the benchmark may use."""
import re

NUMBER = rb"(0|[1-9][0-9]{0,18})"
LINE = re.compile(rb"(write|size) " + NUMBER + rb"|read " + NUMBER + rb" (0|[1-9][0-9]{0,2})")


def in_domain(data):
    """Lines `write <l>`, `size <l>` or `read <l> <byte>`, each ended by a newline, 100,000 bytes at most."""
    if len(data) > 100_000 or (data and not data.endswith(b"\n")):
        return False
    for line in data.split(b"\n")[:-1]:
        m = LINE.fullmatch(line)
        if not m or int(m[2] or m[3]) >= 1 << 63 or int(m[4] or 0) > 255:
            return False
    return True
