"""The input domain of jimtcl-s4-regexp, as code. in_domain(data) is True for every input the benchmark may use."""
import re

LIMIT = 1_000_000
MAX_STEPS = 1_000_000           # places the matcher can be in while it looks for one match, summed over the line
MAX_BACKOFF = 100_000_000       # characters walked again while simple repeats give characters back
MAX_ITERATIONS = 1_000          # of one repeated group: each is several calls deep in the original
MAX_DEPTH = 250                 # nested parentheses
VALID_CFLAGS = frozenset(c for c in range(64) if (c & ~(2 | 4 | 8 | 32)) == 0)
VALID_EFLAGS = frozenset((0, 16))

M_LINE = re.compile(rb"m (0|[1-9][0-9]?) (0|16) ([1-9][0-9]{0,2}) (-|(?:[0-9a-f]{2})+) (-|(?:[0-9a-f]{2})+)")
A_LINE = re.compile(rb"a (0|[1-9][0-9]?) (0|16) (-|(?:[0-9a-f]{2})+) (-|(?:[0-9a-f]{2})+)")
E_LINE = re.compile(rb"e (0|-?[1-9][0-9]{0,2}) (0|[1-9][0-9]{0,2})")

COUNT = re.compile(r"\{([0-9]+)([^}]*)(\}?)", re.S)
ESCAPE = re.compile(r"u\{[0-9a-fA-F]{1,6}\}|u[0-9a-fA-F]{1,4}|U[0-9a-fA-F]{1,8}|x[0-9a-fA-F]{1,2}|.", re.S)
BIG = 1_000_000


class Rejected(Exception):
    pass


def _decode_utf8(tok):
    if tok == b"-":
        return ""
    raw = bytes.fromhex(tok.decode("ascii"))
    if b"\x00" in raw:
        return None
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _expanded(pat):
    """What is left of a pattern compiled with REG_EXPANDED (flag 32)."""
    return re.sub(r"(\\)|[ \t\r\n\f\v]|#[^\n]*", lambda m: m.group(1) or "", pat)


class _Cost:
    """Upper bound on the work of the backtracking matcher.

    The pattern is read once into nested lists; then every way through it is counted, position by position.
    Where the reader is not sure it errs on the side of matching more, so the bound stays a bound. Items:
    ("char", test), ("edge", test), ("group", branches), ("simple", test, min, max), ("loop", branches, min, max).
    A test of None matches any character."""

    def __init__(self, pat, s, cflags, every_match):
        self.pat, self.s, self.i = pat, s, 0
        self.nocase, self.newlines, self.newline_stop = cflags & 2, cflags & 4, cflags & 8
        self.every_match = every_match
        self.exact = True       # False once any test may accept more than the original does
        self.steps = self.backoff = 0
        self.items = 0

    # -- reading

    def branches(self, depth):
        if depth > MAX_DEPTH:
            raise Rejected
        out = [[]]
        while self.i < len(self.pat):
            c = self.pat[self.i]
            if c == ")" and depth:
                break
            if c == "|":
                self.i += 1
                out.append([])
                continue
            item = self.atom(depth)
            lo, hi = self.count()
            if lo is not None:
                if item[0] == "char":
                    item = ("simple", item[1], lo, hi)
                elif item[0] == "group":
                    item = ("loop", item[1], lo, hi)
            self.items += item[0] != "char"
            out[-1].append(item)
        return out

    def atom(self, depth):
        c = self.pat[self.i]
        self.i += 1
        if c == "(":
            if self.pat.startswith("?:", self.i):
                self.i += 2
            inner = self.branches(depth + 1)
            self.i += 1
            return ("group", inner)
        if c == "[":
            return ("char", self.char_set())
        if c == ".":
            return ("char", self.loose(None))
        if c == "^":
            return ("edge", self.line_start)
        if c == "$":
            return ("edge", self.loose(None))
        if c == "\\":
            e = self.escape()
            if e in ("A", "Z", "<", ">", "m", "M"):
                return ("edge", self.loose(None))
            if e == "d":
                return ("char", lambda x: "0" <= x <= "9")
            return ("char", self.loose(None))
        return ("char", self.literal(c))

    def loose(self, test):
        self.exact = False
        return test

    def line_start(self, p):
        self.exact = False
        return p == 0 or self.every_match or (self.newlines and self.s[p - 1] == "\n")

    def literal(self, c):
        if not self.nocase:
            return lambda x: x == c
        forms = {c, c.upper(), c.lower(), c.title(), c.upper().lower(), c.lower().upper()}
        if not c.isascii():
            return self.loose(lambda x: not x.isascii() or x.upper() in forms or x.lower() in forms)
        forms |= {"i": {"\u0131"}, "s": {"\u017f"}}.get(c.lower(), set())
        return lambda x: x in forms

    def escape(self):
        m = ESCAPE.match(self.pat, self.i)
        if m is None:
            return ""
        t = m.group(0)
        if ord(t[0]) >= 0x80:           # the original reads one byte of it, as a signed char
            raise Rejected
        if len(t) == 9 and t[0] == "U" and t[1] in "89abcdefABCDEF":
            raise Rejected              # more than 31 bits
        self.i = m.end()
        return t

    def char_set(self):
        pat, first, ranges, plain = self.pat, self.i, [], not self.nocase
        if pat.startswith("^", self.i):
            self.i += 1
        negated = self.i > first
        if pat[self.i:self.i + 1] in ("]", "-"):
            ranges.append((pat[self.i], pat[self.i]))
            self.i += 1
        while self.i < len(pat) and pat[self.i] != "]":
            c = pat[self.i]
            self.i += 1
            if c == "[" and pat.startswith(":", self.i):
                end = re.compile(r":[a-z]+:\]").match(pat, self.i)
                if end:
                    self.i = end.end()
                plain = False
                continue
            if c == "\\":
                self.escape()
                plain = False
                continue
            d = c
            if pat.startswith("-", self.i) and pat[self.i + 1:self.i + 2] not in ("", "]"):
                d = pat[self.i + 1]
                self.i += 2
                if d == "\\":
                    self.escape()
                    plain = False
            ranges.append((min(c, d), max(c, d)))
        self.i += 1
        if not plain:
            return self.loose(None)
        self.exact = self.exact and not negated and not self.newline_stop
        return lambda x: any(a <= x <= b for a, b in ranges) != negated

    def count(self):
        c = self.pat[self.i:self.i + 1]
        if c in ("*", "+", "?") and c:
            self.i += 1
            lo, hi = {"*": (0, BIG), "+": (1, BIG), "?": (0, 1)}[c]
        else:
            m = COUNT.match(self.pat, self.i)
            if m is None:
                return None, None
            rest = m.group(2)
            digits = re.sub(r"^.[ \t\n\v\f\r]*\+?", "", rest, flags=re.S)
            if len(m.group(1)) > 9 or re.match(r"[0-9]{10}", digits) or re.match(r".[ \t\n\v\f\r]*-[0-9]", rest, re.S):
                raise Rejected          # strtoul wraps, or the result does not fit an int
            self.i = m.end()
            lo = int(m.group(1))
            more = re.match(r"[0-9]+", digits)
            hi = lo if not rest else int(more.group(0)) if more else BIG
            if hi != BIG and hi >= 100 or lo >= 100:
                lo, hi = min(lo, 100), 100      # an error in the original
        if self.pat.startswith("?", self.i):
            self.i += 1
        return lo, hi

    # -- counting

    def empty(self, item):
        """Can the item match nothing? The original keeps the count of an inner repeated group while the outer one
        goes round, so on a later round the inner group may be skipped whatever its minimum is."""
        kind = item[0]
        if kind == "char":
            return False
        if kind == "edge" or kind == "loop":
            return True
        if kind == "simple":
            return item[2] == 0
        return any(all(map(self.empty, b)) for b in item[1])

    def spend(self, ways):
        self.steps += sum(ways.values()) + 1
        if self.steps > MAX_STEPS:
            raise Rejected

    def run(self, items, ways, nested):
        s, n = self.s, len(self.s)
        for item in items:
            if not ways:
                break
            self.spend(ways)
            kind, test = item[0], item[1]
            if kind == "char":
                ways = {p + 1: w for p, w in ways.items() if p < n and (test is None or test(s[p]))}
            elif kind == "edge":
                if test is not None:
                    ways = {p: w for p, w in ways.items() if test(p)}
            elif kind == "group":
                ways = self.alternatives(test, ways, nested)
            elif kind == "simple":
                lo, hi, out = item[2], item[3], {}
                for p, w in ways.items():
                    k, most = 0, min(hi, n - p)
                    while k < most and (test is None or test(s[p + k])):
                        k += 1
                    self.steps += w * (k + 1)
                    self.backoff += w * k * k // 2
                    if self.steps > MAX_STEPS or self.backoff > MAX_BACKOFF:
                        raise Rejected
                    for q in range(p + lo, p + k + 1):
                        out[q] = out.get(q, 0) + w
                ways = out
            else:
                if nested:
                    self.exact = False
                lo, hi, out = 0 if nested else item[2], item[3], {}
                if hi >= 100 and any(all(map(self.empty, b)) for b in test):
                    raise Rejected      # goes round without moving until the stack is used up
                k = 0
                while ways:
                    if k >= lo:
                        for p, w in ways.items():
                            out[p] = out.get(p, 0) + w
                    if k == hi:
                        break
                    k += 1
                    if k > MAX_ITERATIONS:
                        raise Rejected
                    ways = self.alternatives(test, ways, True)
                ways = out
        return ways

    def alternatives(self, branches, ways, nested):
        if len(branches) == 1:
            return self.run(branches[0], ways, nested)
        out = {}
        for b in branches:
            for p, w in self.run(b, ways, nested).items():
                out[p] = out.get(p, 0) + w
        return out

    def check(self):
        top = self.branches(0)
        if self.items > 1_000:
            raise Rejected
        for start in range(len(self.s) + 1):
            if self.alternatives(top, {start: 1}, False) and self.exact and not self.every_match:
                break


def _check_pattern_and_string(pat, s, cflags, every_match):
    if len(pat) > 20_000 or len(s) > 200_000:
        return False
    if cflags & 32:
        pat = _expanded(pat)
    if pat.count("|") > 2_000:
        return False
    try:
        _Cost(pat, s, cflags, every_match).check()
    except Rejected:
        return False
    return True


def in_domain(data):
    if len(data) > LIMIT:
        return False
    if not data:
        return True
    if not data.endswith(b"\n"):
        return False
    total_work = 0
    for line in data[:-1].split(b"\n"):
        m = M_LINE.fullmatch(line)
        if m is not None:
            cflags = int(m.group(1))
            eflags = int(m.group(2))
            nmatch = int(m.group(3))
            if cflags not in VALID_CFLAGS or eflags not in VALID_EFLAGS or not (1 <= nmatch <= 101):
                return False
            pat = _decode_utf8(m.group(4))
            s = _decode_utf8(m.group(5))
            if pat is None or s is None:
                return False
            if not _check_pattern_and_string(pat, s, cflags, False):
                return False
            total_work += max(1, len(pat) + len(s))
            if total_work > 500_000:
                return False
            continue
        m = A_LINE.fullmatch(line)
        if m is not None:
            cflags = int(m.group(1))
            eflags = int(m.group(2))
            if cflags not in VALID_CFLAGS or eflags not in VALID_EFLAGS:
                return False
            pat = _decode_utf8(m.group(3))
            s = _decode_utf8(m.group(4))
            if pat is None or s is None:
                return False
            if not _check_pattern_and_string(pat, s, cflags, True):
                return False
            total_work += max(1, len(pat) + len(s))
            if total_work > 500_000:
                return False
            continue
        m = E_LINE.fullmatch(line)
        if m is not None:
            bsz = int(m.group(2))
            if bsz > 128:
                return False
            total_work += 1
            if total_work > 500_000:
                return False
            continue
        return False
    return True
