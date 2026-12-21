"""The input domain of pokerkit-s4-holdem, as code. in_domain(data) is True for every input the benchmark may use."""
import re

MAX_BYTES = 300_000
MAX_LINES = 5_000
MAX_WORK = 3_000          # see `work` below
MAX_CHIPS = 10 ** 12
MAX_PLAYERS = 30

INT = re.compile(r"0|-?[1-9][0-9]{0,12}")
CARD = re.compile(r"[2-9TJQKA][cdhs]")
CARD_TEXT = re.compile(r"(?=.*[A-Za-z?,])[0-9A-Za-z?,]{1,120}")  # cards, well-formed or not
AUTO = re.compile(r"\.|[ACBRHDNSKPL]+")
RAKE = re.compile(r"([0-9]{1,4})/([0-9]{1,4}):(-|[0-9]{1,13}):[01]")


def is_int(text, low, high):
    return INT.fullmatch(text) is not None and low <= int(text) <= high


def is_values(text, low, players):
    """A number, a comma-separated list by seat, or a comma-separated mapping `seat:amount`."""
    items = text.split(",")
    if len(items) > 40:
        return False
    if ":" in text:
        pairs = [item.split(":") for item in items]
        return players >= 1 and all(len(p) == 2 and is_int(p[0], -players, players - 1)
                                    and is_int(p[1], low, MAX_CHIPS) for p in pairs) \
            and len({p[0] for p in pairs}) == len(pairs)
    if len(items) == 2 and items[1] == "":  # `5,` is a list of one
        items.pop()
    return all(is_int(item, low, MAX_CHIPS) for item in items)


def is_rake(text):
    m = RAKE.fullmatch(text)
    return text == "-" or m is not None and int(m[1]) <= int(m[2]) <= 1000 and int(m[2]) >= 1 \
        and (m[3] == "-" or int(m[3]) <= MAX_CHIPS)


def is_deck(text):
    if text == ".":
        return True
    found = CARD.findall(text)
    return "".join(found) == text and len(set(found)) == len(found)


def is_cards(text):
    """`-`, a count, `.` for no cards, or a card string that need not be well-formed."""
    return text in ("-", ".") or is_int(text, -5, 60) or CARD_TEXT.fullmatch(text) is not None


def is_board(text):
    """A card on the board always has a known rank."""
    plain = text.replace("10", "T").replace(",", "")
    return is_cards(text) and "?" not in plain[::2]


def is_shown(text):
    return text in ("0", "1") or is_cards(text) and not is_int(text, -5, 60)


def setting(key, value, players):
    if key == "players":
        return is_int(value, -1, MAX_PLAYERS)
    if key in ("antes", "blinds", "stacks"):
        return is_values(value, -MAX_CHIPS, players)
    if key == "min":
        return is_int(value, -5, MAX_CHIPS)
    if key == "chip":
        return is_int(value, 1, MAX_CHIPS)
    if key == "boards":
        return is_int(value, -1, 4)
    if key in ("trim", "full"):
        return value in ("0", "1")
    if key == "mode":
        return value in ("T", "C")
    if key == "auto":
        return AUTO.fullmatch(value) is not None
    if key == "rake":
        return is_rake(value)
    return key == "deck" and is_deck(value)


def seat(players):
    return lambda text: text == "-" or is_int(text, 0, max(players, 2) - 1)


def in_domain(data):
    if len(data) > MAX_BYTES:
        return False
    try:
        lines = data.decode("ascii").split("\n")
    except UnicodeDecodeError:
        return False
    if lines[-1] == "":
        lines.pop()
    if not 1 <= len(lines) <= MAX_LINES or not lines[0].startswith("new"):
        return False
    players = boards = work = 0
    for line in lines:
        name, *args = line.split(" ")
        if name == "new":
            pairs = [a.split("=") for a in args]
            if any(len(p) != 2 for p in pairs) or len({p[0] for p in pairs}) != len(pairs):
                return False
            opts = dict(pairs)
            count, width = opts.get("players", "2"), opts.get("boards", "1")
            if INT.fullmatch(count) is None or INT.fullmatch(width) is None:
                return False
            players, boards = int(count), int(width)
            if not all(setting(k, v, players) for k, v in pairs):
                return False
            work += players * players * max(boards, 1)
        elif name == "hands" and not args:
            work += players * players * max(boards, 1)
        elif name == "dump" and not args:
            pass
        elif name == "dealable":
            if len(args) != 1 or not (args[0] == "-" or is_int(args[0], -5, 60)):
                return False
        else:
            if name == "can" and args:
                name, *args = args
            who = seat(players)
            forms = {
                "ante": (who,), "collect": (), "blind": (who,), "burn": (is_cards,), "hole": (is_cards, who),
                "board": (is_board,), "fold": (), "call": (),
                "raise": (lambda t: t == "-" or is_int(t, -MAX_CHIPS, MAX_CHIPS),),
                "runout": (lambda t: t == "-" or is_int(t, 1, 10), who),
                "show": (is_shown, who), "kill": (who,), "push": (), "pull": (who,), "noop": (),
            }.get(name)
            if forms is None or len(args) > len(forms) or not all(f(a) for f, a in zip(forms, args)):
                return False
            if name == "show":
                work += players
    return work <= MAX_WORK
