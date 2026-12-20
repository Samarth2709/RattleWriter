"""Runner for pokerkit-s2-lookups: evaluates lookup queries over all eleven pokerkit lookup tables.

See README.md for the input and output format.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

from pokerkit.lookups import (  # noqa: E402
    BadugiLookup,
    EightOrBetterLookup,
    KuhnPokerLookup,
    LeducHoldemLookup,
    Numeral211HoldemLookup,
    RegularLookup,
    RhodeIslandHoldemLookup,
    ShortDeckHoldemLookup,
    Standard2Lookup,
    StandardBadugiLookup,
    StandardLookup,
)

LOOKUPS = {
    "standard": StandardLookup(),
    "standard2": Standard2Lookup(),
    "short_deck": ShortDeckHoldemLookup(),
    "eob": EightOrBetterLookup(),
    "regular": RegularLookup(),
    "badugi": BadugiLookup(),
    "standard_badugi": StandardBadugiLookup(),
    "kuhn": KuhnPokerLookup(),
    "leduc": LeducHoldemLookup(),
    "rhode_island": RhodeIslandHoldemLookup(),
    "numeral211": Numeral211HoldemLookup(),
}


def main():
    lines = sys.stdin.buffer.read().decode("ascii").split("\n")
    if lines and lines[-1] == "":
        lines.pop()

    out = []
    for line in lines:
        if line.startswith("cmp "):
            left, right = line[4:].split(" | ")
            lp = left.split(" ", 1)
            rp = right.split(" ", 1)
            l1 = LOOKUPS[lp[0]]
            c1 = lp[1] if len(lp) == 2 else ""
            l2 = LOOKUPS[rp[0]]
            c2 = rp[1] if len(rp) == 2 else ""
            try:
                e1 = l1.get_entry(c1)
                e2 = l2.get_entry(c2)
            except (ValueError, KeyError) as exc:
                out.append("error: " + type(exc).__name__)
            else:
                bits = "%d%d%d%d%d%d" % (
                    e1 < e2,
                    e1 <= e2,
                    e1 == e2,
                    e1 != e2,
                    e1 > e2,
                    e1 >= e2,
                )
                uniq = len({e1, e2})
                out.append(
                    "%s %d %d %s | %d %s"
                    % (bits, uniq, e1.index, e1.label.value, e2.index, e2.label.value)
                )
        else:
            parts = line.split(" ", 2)
            op = parts[0]
            lookup = LOOKUPS[parts[1]]
            cards = parts[2] if len(parts) == 3 else ""
            try:
                if op == "has":
                    out.append("1" if lookup.has_entry(cards) else "0")
                elif op == "get":
                    e = lookup.get_entry(cards)
                    out.append("%d %s" % (e.index, e.label.value))
                elif op == "getn":
                    e = lookup.get_entry_or_none(cards)
                    if e is None:
                        out.append("none")
                    else:
                        out.append("%d %s" % (e.index, e.label.value))
            except (ValueError, KeyError) as exc:
                out.append("error: " + type(exc).__name__)

    sys.stdout.buffer.write(("\n".join(out) + "\n").encode("ascii"))


if __name__ == "__main__":
    main()
