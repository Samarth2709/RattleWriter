"""The input domain of pokerkit-s2-lookups, as code. in_domain(data) is True for every input the benchmark may use."""

LOOKUPS = frozenset({
    "standard",
    "standard2",
    "short_deck",
    "eob",
    "regular",
    "badugi",
    "standard_badugi",
    "kuhn",
    "leduc",
    "rhode_island",
    "numeral211",
})

MAX_BYTES = 300_000
MAX_LINES = 20_000
MAX_RAW_CARDS = 60
MAX_NORM_LEN = 22  # at most 11 cards: 41^11 < 2^60 < 2^63


def _cards_ok(cards):
    if "|" in cards or len(cards) > MAX_RAW_CARDS:
        return False
    norm = cards.replace("10", "T").replace(",", "")
    return sum(len(tok) for tok in norm.split()) <= MAX_NORM_LEN


def in_domain(data):
    if len(data) > MAX_BYTES:
        return False
    try:
        text = data.decode("ascii")
    except UnicodeDecodeError:
        return False
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    if not 1 <= len(lines) <= MAX_LINES:
        return False
    for line in lines:
        if any(not 0x20 <= ord(c) <= 0x7E for c in line):
            return False
        if line.startswith(("has ", "get ", "getn ")):
            parts = line.split(" ", 2)
            if len(parts) < 2 or parts[1] not in LOOKUPS:
                return False
            cards = parts[2] if len(parts) == 3 else ""
            if not _cards_ok(cards):
                return False
        elif line.startswith("cmp "):
            sides = line[4:].split(" | ")
            if len(sides) != 2:
                return False
            for side in sides:
                sp = side.split(" ", 1)
                if sp[0] not in LOOKUPS:
                    return False
                cards = sp[1] if len(sp) == 2 else ""
                if not _cards_ok(cards):
                    return False
        else:
            return False
    return True
