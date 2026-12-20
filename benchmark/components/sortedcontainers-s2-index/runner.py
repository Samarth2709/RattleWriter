"""Runner for sortedcontainers-s2-index: drives the sublists and the positional index of one SortedList.

See README.md for the input and output format.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

from sortedcontainers import SortedList  # noqa: E402


def new(load, text):
    """A SortedList with exactly these sublists, for example [1,2,3|4,5,6,7], and no index yet."""
    sl = SortedList()
    sl._load = int(load)
    if text != "[]":
        sl._lists = [[int(v) for v in sub.split(",")] for sub in text[1:-1].split("|")]
        sl._maxes = [sub[-1] for sub in sl._lists]
        sl._len = sum(len(sub) for sub in sl._lists)
    return sl


def exists(sl, pos, idx, extra):
    return pos < len(sl._lists) and idx < len(sl._lists[pos]) + extra


def numbers(values):
    return ",".join(map(str, values))


def step(sl, op, a):
    if op == "add":
        sl.add(a[0])
        return "ok"
    if op == "at":
        return "%d %d" % sl._pos(a[0])
    if op == "loc":
        return str(sl._loc(a[0], a[1])) if exists(sl, a[0], a[1], 1) else "none"
    if op == "del":
        pos, idx = sl._pos(a[0])
        sl._delete(pos, idx)
        return "%d %d" % (pos, idx)
    if op == "delat":
        if not exists(sl, a[0], a[1], 0):
            return "none"
        sl._delete(a[0], a[1])
        return "ok"
    if op == "dump":
        return "len=%d load=%d offset=%d index=[%s] maxes=[%s] lists=[%s]" % (
            sl._len, sl._load, sl._offset, numbers(sl._index), numbers(sl._maxes),
            "|".join(numbers(sub) for sub in sl._lists))
    raise SystemExit("bad op: " + op)


def main():
    sl = SortedList()
    out = []
    for line in sys.stdin.buffer.read().decode("ascii").split("\n"):
        if not line:
            continue
        op, *args = line.split(" ")
        if op == "new":
            sl = new(args[0], args[1])
            out.append("ok\n")
            continue
        try:
            out.append(step(sl, op, [int(x) for x in args]) + "\n")
        except IndexError:
            out.append("error: IndexError\n")
    sys.stdout.buffer.write("".join(out).encode("ascii"))


if __name__ == "__main__":
    main()
