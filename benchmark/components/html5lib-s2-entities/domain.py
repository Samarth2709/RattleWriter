"""The input domain of html5lib-s2-entities, as code. in_domain(data) is True for every input the benchmark may use."""
import re

MAX_BYTES = 1_000_000
MAX_DIGITS = 4_000
MODES = frozenset(("d", "q", "s", "u"))
ESCAPES = {"\\": "\\", "n": "\n", "r": "\r", "t": "\t", "f": "\f", "0": "\0"}
HEX_RE = re.compile(r"[0-9A-Fa-f]+")
DEC_RE = re.compile(r"[0-9]+")


def _unescape(raw):
    out = []
    i = 0
    n = len(raw)
    while i < n:
        ch = raw[i]
        if ch == "\\":
            if i + 1 >= n or raw[i + 1] not in ESCAPES:
                return None
            out.append(ESCAPES[raw[i + 1]])
            i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def in_domain(data):
    if len(data) > MAX_BYTES:
        return False
    try:
        lines = data.decode("utf-8").split("\n")
    except UnicodeDecodeError:
        return False
    for line in lines:
        if not line:
            continue
        if len(line) < 2 or line[0] not in MODES or line[1] != " ":
            return False
        text = _unescape(line[2:])
        if text is None:
            return False
        if text.startswith("#"):
            rest = text[1:]
            if rest.startswith(("x", "X")):
                m = HEX_RE.match(rest[1:])
                if m:
                    digits = m.group(0)
                    if len(digits) > MAX_DIGITS or int(digits, 16) >= 1 << 63:
                        return False
            else:
                m = DEC_RE.match(rest)
                if m:
                    digits = m.group(0)
                    if len(digits) > MAX_DIGITS or int(digits, 10) >= 1 << 63:
                        return False
    return True
