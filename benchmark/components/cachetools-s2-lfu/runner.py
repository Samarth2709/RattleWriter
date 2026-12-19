"""Runner for cachetools-s2-lfu: drives one LFUCache from a script on stdin.

See README.md for the input and output format.
"""
import copy
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

from cachetools import LFUCache  # noqa: E402


def step(cache, op, a):
    if op == "set":
        cache[a[0]] = a[1]
        return cache, "ok"
    if op == "get":
        return cache, str(cache[a[0]])
    if op == "getd":
        return cache, str(cache.get(a[0], a[1]))
    if op == "del":
        del cache[a[0]]
        return cache, "ok"
    if op == "pop":
        return cache, str(cache.pop(a[0]))
    if op == "popd":
        return cache, str(cache.pop(a[0], a[1]))
    if op == "popitem":
        k, v = cache.popitem()
        return cache, "%d %d" % (k, v)
    if op == "setdefault":
        return cache, str(cache.setdefault(a[0], a[1]))
    if op == "has":
        return cache, "1" if a[0] in cache else "0"
    if op == "len":
        return cache, str(len(cache))
    if op == "clear":
        cache.clear()
        return cache, "ok"
    if op == "copy":
        return copy.copy(cache), "ok"
    if op == "state":
        keys = ",".join(str(k) for k in cache)
        return cache, "size=%d max=%d keys=%s" % (cache.currsize, cache.maxsize, keys)
    if op == "drain":
        c = copy.copy(cache)
        order = []
        while len(c):
            order.append("%d:%d" % c.popitem())
        return cache, "drain=" + ",".join(order)
    raise SystemExit("bad op: " + op)


def main():
    lines = sys.stdin.buffer.read().decode("ascii").split("\n")
    head = lines[0].split()
    out = []
    try:
        if len(head) > 2:
            cache = LFUCache(int(head[1]), getsizeof=lambda v: v)
        else:
            cache = LFUCache(int(head[1]))
    except ValueError:
        sys.stdout.buffer.write(b"error: ValueError\n")
        return
    out.append("ok")
    for line in lines[1:]:
        if not line:
            continue
        parts = line.split()
        try:
            cache, res = step(cache, parts[0], [int(x) for x in parts[1:]])
        except KeyError:
            res = "error: KeyError"
        except ValueError:
            res = "error: ValueError"
        out.append(res)
    sys.stdout.buffer.write(("\n".join(out) + "\n").encode("ascii"))


if __name__ == "__main__":
    main()
