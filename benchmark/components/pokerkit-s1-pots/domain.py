"""The input domain of pokerkit-s1-pots, as code. in_domain(data) is True for every input the benchmark may use."""
import re

NUMBER = re.compile(r"0|[1-9][0-9]{0,15}")
CHIPS = 10 ** 12      # a stack, a bet or an ante
POT = 10 ** 15        # a rake cap or one part of a frozen pot
MAX_SEATS = 1000      # so the chips of a table stay below 10^15, and times 1000 below 10^18
MAX_BYTES = 300_000


def number(text, low, high):
    return NUMBER.fullmatch(text) is not None and low <= int(text) <= high


def effective_ante(seats, i):
    """Heads-up the antes are listed for the other player; nobody antes more than their stack."""
    return min(seats[1 - i if len(seats) == 2 else i][4], seats[i][0])


def table_ok(trim, seats):
    if not 2 <= len(seats) <= MAX_SEATS or not any(s[3] for s in seats):
        return False
    if any(not bet <= put <= stack for stack, put, bet, _, _ in seats):
        return False
    # Without trimming, every ante is in the pot as soon as anything is.
    return trim or all(s[1] == s[2] for s in seats) or \
        all(s[1] - s[2] >= effective_ante(seats, i) for i, s in enumerate(seats))


def in_domain(data):
    if len(data) > MAX_BYTES:
        return False
    try:
        lines = data.decode("ascii").split("\n")
    except UnicodeDecodeError:
        return False
    if lines[-1] == "":
        lines.pop()
    tables = []  # [trim, seats, number of frozen pots or None]
    for line in lines:
        f = line.split(" ")
        if f[0] == "table" and len(f) == 5:
            if f[1] not in ("0", "1") or not number(f[3], 1, 1000) or not number(f[2], 0, int(f[3])):
                return False
            if f[4] != "-" and not number(f[4], 0, POT):
                return False
            tables.append([f[1] == "1", [], None])
        elif not tables:
            return False
        elif f[0] == "seat" and len(f) == 6:
            if tables[-1][2] is not None or f[4] not in ("0", "1") or not number(f[1], 1, CHIPS):
                return False
            if not all(number(x, 0, CHIPS) for x in (f[2], f[3], f[5])):
                return False
            tables[-1][1].append([int(x) for x in f[1:]])
        elif f == ["frozen"] and tables[-1][2] is None:
            tables[-1][2] = 0
        elif f[0] == "pot" and len(f) == 4 and tables[-1][2] is not None:
            tables[-1][2] += 1
            if tables[-1][2] > MAX_SEATS or not number(f[1], 0, POT) or not number(f[2], 0, POT):
                return False
            if f[3] != "-":
                players = f[3].split(",")
                if not all(number(p, 0, len(tables[-1][1]) - 1) for p in players):
                    return False
                if any(int(a) >= int(b) for a, b in zip(players, players[1:])):
                    return False
        else:
            return False
    return bool(tables) and all(table_ok(trim, seats) for trim, seats, _ in tables)
