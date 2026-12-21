"""Runner for jmespath-s1-comparator: one comparison per input line.

See README.md for the input and output format.
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

from jmespath.visitor import TreeInterpreter  # noqa: E402


def literal(text):
    return {"type": "literal", "value": json.loads(text), "children": []}


def compare(line):
    op, left, right = line.split("\t")
    node = {"type": "comparator", "value": op, "children": [literal(left), literal(right)]}
    try:
        return json.dumps(TreeInterpreter().visit(node, None))
    except TypeError:
        return "error: TypeError"


def main():
    sys.setrecursionlimit(20000)  # nesting is bounded by the domain, not by Python's default limit
    out = []
    for line in sys.stdin.buffer.read().decode("utf-8").split("\n"):
        if line:
            out.append(compare(line) + "\n")
    sys.stdout.buffer.write("".join(out).encode("ascii"))


if __name__ == "__main__":
    main()
