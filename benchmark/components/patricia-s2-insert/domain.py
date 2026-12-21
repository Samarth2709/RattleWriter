"""The input domain of patricia-s2-insert: in_domain(data) says whether an input is a fair test."""
import re

MAX_INPUT = 2_000_000
MAX_LINKS = 3_000
MAX_WORK = 20_000_000
INSERT = re.compile(rb"insert (-|(?:[0-9a-f]{2})+) (0|-?[1-9][0-9]{0,18})\Z")


def shared(a, b):
    """Length of the common prefix of two byte strings."""
    lo, hi = 0, min(len(a), len(b))
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if a[lo:mid] == b[lo:mid]:
            lo = mid
        else:
            hi = mid - 1
    return lo


def links(keys, kind):
    """An upper bound on the links (first child, next sibling) from the root to any node, as the README defines it."""
    keys = sorted(set(keys))
    cut = [0]
    for a, b in zip(keys, keys[1:]):
        n = shared(a, b)
        while kind == b"str" and n < len(b) and b[n] & 0xC0 == 0x80:
            n -= 1
        cut.append(n)
    cut.append(0)
    cost = [len(k) // 126 + 2 for k in keys]
    stack, total = [], 0  # places where the current key branches off, with the number of smaller branches
    for i in range(1, len(keys)):
        while stack and stack[-1][0] > cut[i]:
            total -= stack.pop()[1]
        if not stack or stack[-1][0] < cut[i]:
            stack.append([cut[i], 1])
            total += 1
        stack[-1][1] += 1
        total += 1
        cost[i] += total
    stack = []  # places where a larger key branches off
    for i in range(len(keys) - 2, -1, -1):
        while stack and stack[-1] > cut[i + 1]:
            stack.pop()
        if not stack or stack[-1] < cut[i + 1]:
            stack.append(cut[i + 1])
        cost[i] += len(stack)
    return max(cost, default=0)


def in_domain(data):
    if len(data) > MAX_INPUT:
        return False
    lines = (data[:-1] if data.endswith(b"\n") else data).split(b"\n")
    kind = lines[0]
    if kind not in (b"bytes", b"str"):
        return False
    keys, size, work = [], 0, 0
    for line in lines[1:]:
        if line == b"dump":
            work += size + 10
            continue
        m = INSERT.match(line)
        if not m or not -(1 << 63) <= int(m.group(2)) < 1 << 63:
            return False
        key = b"" if m.group(1) == b"-" else bytes.fromhex(m.group(1).decode("ascii"))
        if kind == b"str":
            try:
                key.decode("utf-8")
            except UnicodeDecodeError:
                return False
        keys.append(key)
        size += 40 + 2 * len(key)
    most = links(keys, kind)
    return most <= MAX_LINKS and work + len(keys) * most + size <= MAX_WORK
