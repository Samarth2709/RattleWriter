"""The input domain of valkey-s3-listpack, as code. in_domain(data) is True for every input the benchmark may use."""
import re

BYTES = re.compile(rb"-|(?:[0-9a-f]{2})+(?:\*[1-9][0-9]{0,7})?(?:\+(?:[0-9a-f]{2})+(?:\*[1-9][0-9]{0,7})?)*")
INT = re.compile(rb"0|-?[1-9][0-9]{0,19}")
I64 = (-(1 << 63), (1 << 63) - 1)


def number(tok, lo, hi):
    """The integer in tok if it is canonical decimal between lo and hi, else None."""
    if not INT.fullmatch(tok):
        return None
    v = int(tok)
    return v if lo <= v <= hi else None


def length(tok):
    """The length of the byte string tok stands for, or None if it is malformed."""
    if not BYTES.fullmatch(tok):
        return None
    if tok == b"-":
        return 0
    n = 0
    for part in tok.split(b"+"):
        unit, _, times = part.partition(b"*")
        n += len(unit) // 2 * int(times or 1)
    return n


class Num:
    def __init__(self, lo, hi):
        self.lo, self.hi = lo, hi

    def __call__(self, tok):
        return number(tok, self.lo, self.hi)


class Str:
    """A byte string of lo to hi bytes; its value is its length."""
    def __init__(self, hi, lo=0):
        self.lo, self.hi = lo, hi

    def __call__(self, tok):
        n = length(tok)
        return n if n is not None and self.lo <= n <= self.hi else None


class Word:
    def __init__(self, *words):
        self.words = [w.encode() for w in words]

    def __call__(self, tok):
        return self.words.index(tok) if tok in self.words else None


COMMANDS = {}
MAX_INPUT = 1_000_000    # bytes of script
MAX_SIZE = 40_000_000    # bytes of data all commands together may add
MAX_WORK = 300_000_000    # sum over the commands of (passes over the data + 1) * (data so far)

SLOT, TIMES, WHERE, TEXT = Num(0, 3), Num(0, 70_000), Word("before", "after", "replace"), Str(20_000_000)


def lp_walk(a, size, st):        # looks at the whole listpack a few times at most
    return 0, 1


COMMANDS.update({
    "lp use": ([SLOT], lp_walk), "lp new": ([Num(0, 1_000_000)], lambda a, size, st: (0, 0)),
    "lp append": ([TEXT, TIMES], lambda a, size, st: ((a[0] + 10) * a[1], 0)),
    "lp prepend": ([TEXT, TIMES], lambda a, size, st: ((a[0] + 10) * a[1], a[1])),
    "lp appendint": ([Num(-(1 << 62), 1 << 62), TIMES], lambda a, size, st: (11 * a[1], 0)),
    "lp prependint": ([Num(-(1 << 62), 1 << 62), TIMES], lambda a, size, st: (11 * a[1], a[1])),
    **{f"lp {w}": ([], lp_walk) for w in ("first", "last", "start", "next", "prev", "meta", "delete", "info", "dump")},
    "lp seek": ([Num(*I64)], lp_walk), "lp find": ([TEXT, Num(0, 1000)], lp_walk),
    "lp insert": ([WHERE, TEXT], lambda a, size, st: (a[1] + 10, 1)),
    "lp insertint": ([WHERE, Num(*I64)], lambda a, size, st: (11, 1)), "lp insertmeta": ([WHERE, Num(*I64)], lambda a, size, st: (11, 1)),
    "lp deletefrom": ([Num(0, I64[1])], lp_walk), "lp deleterange": ([Num(*I64), Num(0, I64[1])], lp_walk),
    "lp deletebatch": ([Num(-100_000, 100_000), Num(1, 100_000), Num(0, 1000)], lambda a, size, st: (0, a[2] + 1)),
    "lp merge": ([SLOT, SLOT], lambda a, size, st: (size, 1)), "lp copy": ([SLOT], lambda a, size, st: (size, 1)),
    "lp load": ([Num(0, 1), TEXT], lambda a, size, st: (a[1], 2)),
    "lp check": ([Num(0, 1), Num(-1, 1000), TEXT], lambda a, size, st: (a[2], 2)),
    "lp scan": ([Str(3_000_000, 7)], lambda a, size, st: (a[0], 2)), "lp decode": ([Str(9, 1)], lp_walk),
    "lp estimate": ([Num(*I64), Num(0, 10 ** 12)], lp_walk), "lp safe": ([Num(0, 1 << 62)], lp_walk),
    "lp compare": ([TEXT], lp_walk),
    **{f"lp {w}": ([Num(1, 1000), Num(0, 1)], lambda a, size, st: (0, a[0] + 1)) for w in ("randompair", "randomentries", "randompairs")},
    **{f"lp {w}": ([Num(0, 1000), Num(0, 1)], lambda a, size, st: (0, a[0] + 1)) for w in ("randomunique", "randomnext")},
})
COMMANDS["srand"] = ([Num(0, 2147483647)], lambda a, size, st: (0, 0))


def in_domain(data):
    """Complete lines of known commands, with limits on the input, the data it builds and the work it asks for."""
    if len(data) > MAX_INPUT or (data and not data.endswith(b"\n")):
        return False
    size = work = 0  # upper bounds: bytes of data ever added, bytes looked at by all commands together
    state = {}       # what the limits of some commands depend on
    for line in data.split(b"\n")[:-1]:
        words = line.split(b" ")
        if words[0] in (b"srand",):
            name, rest = words[0], words[1:]
        else:
            name, rest = b" ".join(words[:2]), words[2:]
        if name.decode("latin-1") not in COMMANDS:
            return False
        kinds, cost = COMMANDS[name.decode("latin-1")]
        if len(rest) != len(kinds):
            return False
        args = [kind(tok) for kind, tok in zip(kinds, rest)]
        if any(a is None for a in args):
            return False
        added, passes, *extra = cost(args, size, state)
        size += added
        work += (passes + 1) * (size + 64) + sum(extra)
        if size > MAX_SIZE or work > MAX_WORK:
            return False
    return True
