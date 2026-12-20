"""Runner for pokerkit-s1-pots: prints the main and side pots of the poker tables given on stdin.

See README.md for the input and output format.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

from pots import Pot, State  # noqa: E402


def make_rake(num, den, cap):
    """The rake function of a table: the house takes num/den of a pot, rounded down, but at most cap."""
    def rake(amount, state):
        raked = amount * num // den
        if cap is not None and raked > cap:
            raked = cap
        return raked, amount - raked
    return rake


def players_text(indices):
    return ",".join(str(i) for i in indices) if indices else "-"


def show(trim, rake, seats, frozen, out):
    state = State(trim, len(seats))
    state.starting_stacks = tuple(s[0] for s in seats)
    state.payoffs = [-s[1] for s in seats]
    state.bets = [s[2] for s in seats]
    state.statuses = [s[3] == 1 for s in seats]
    state.antes = tuple(s[4] for s in seats)
    state.rake = rake
    state._pots = frozen
    pots = list(state.pots)
    out.append("table %d" % len(pots))
    out.append("antes " + " ".join(str(state.get_effective_ante(i)) for i in range(len(seats))))
    for pot in pots:
        out.append("pot %d %d %d %s" % (pot.raked_amount, pot.unraked_amount, pot.amount,
                                        players_text(pot.player_indices)))


def main():
    out = []
    table = None
    for line in sys.stdin.buffer.read().decode("ascii").split("\n"):
        f = line.split(" ")
        if f[0] == "table":
            if table:
                show(*table, out)
            cap = None if f[4] == "-" else int(f[4])
            table = [f[1] == "1", make_rake(int(f[2]), int(f[3]), cap), [], None]
        elif f[0] == "seat":
            table[2].append([int(x) for x in f[1:]])
        elif f[0] == "frozen":
            table[3] = []
        elif f[0] == "pot":
            players = () if f[3] == "-" else tuple(int(x) for x in f[3].split(","))
            table[3].append(Pot(int(f[1]), int(f[2]), players))
    show(*table, out)
    sys.stdout.buffer.write(("\n".join(out) + "\n").encode("ascii"))


if __name__ == "__main__":
    main()
