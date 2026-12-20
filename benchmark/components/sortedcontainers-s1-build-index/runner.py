"""Runner for sortedcontainers-s1-build-index: builds the positional index for each line of sublist lengths.

See README.md for the input and output format.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

from sortedcontainers import SortedList  # noqa: E402


def main():
    sl = SortedList()
    out = []
    for line in sys.stdin.buffer.read().decode("ascii").split("\n"):
        if not line:
            continue
        # _build_index only looks at the lengths of the sublists, and range(n) has length n.
        sl._lists = [range(int(n)) for n in line.split(" ")]
        del sl._index[:]
        sl._build_index()
        out.append("offset=%d index=[%s]\n" % (sl._offset, ",".join(map(str, sl._index))))
    sys.stdout.buffer.write("".join(out).encode("ascii"))


if __name__ == "__main__":
    main()
