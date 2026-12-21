"""Runner for kconfiglib-s1-expr-value: evaluates expressions over the symbols in a script. See README.md."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))
import expr_value as kc

TYPES = {"unknown": kc.UNKNOWN, "bool": kc.BOOL, "tristate": kc.TRISTATE, "string": kc.STRING, "int": kc.INT, "hex": kc.HEX}
OPS = {"&": kc.AND, "|": kc.OR, "!": kc.NOT, "=": kc.EQUAL, "!=": kc.UNEQUAL, "<": kc.LESS, "<=": kc.LESS_EQUAL,
       ">": kc.GREATER, ">=": kc.GREATER_EQUAL}


class Symbol:
    """A symbol with a fixed value. Every read of tri_value and str_value is recorded."""

    def __init__(self, name, type_, value, reads):
        self.name, self.orig_type, self.reads = name, type_, reads
        self.value = value

    @property
    def tri_value(self):
        self.reads.append(self.name + ".t")
        return "nmy".index(self.value) if self.orig_type in (kc.BOOL, kc.TRISTATE) else 0

    @property
    def str_value(self):
        self.reads.append(self.name + ".s")
        return self.value


def parse(tokens, syms):
    """Prefix notation to the nested tuples of kconfiglib."""
    stack = []
    for t in reversed(tokens):
        if t == "!":
            stack.append((kc.NOT, stack.pop()))
        elif t in OPS:
            left = stack.pop()
            stack.append((OPS[t], left, stack.pop()))
        else:
            stack.append(syms[t])
    return stack.pop()


def main():
    sys.setrecursionlimit(20000)
    out, syms, reads = [], {}, []
    for line in sys.stdin.buffer.read().decode("utf-8").split("\n"):
        op, _, rest = line.partition(" ")
        if op == "sym":
            name, type_, value = rest.split(" ", 2)
            syms[name] = Symbol(name, TYPES[type_], value, reads)
        elif op == "eval":
            del reads[:]
            value = kc.expr_value(parse(rest.split(" "), syms))
            out.append("%d %s\n" % (value, " ".join(reads)))
    sys.stdout.buffer.write("".join(out).encode("utf-8"))


if __name__ == "__main__":
    main()
