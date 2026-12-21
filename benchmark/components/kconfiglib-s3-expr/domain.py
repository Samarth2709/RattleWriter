"""The input domain of kconfiglib-s3-expr, as code. in_domain(data) is True for every input the benchmark may use."""
import re

TEXT = r"[\t -~→漢！😀]*"
CHARS = re.compile(TEXT)
LINE = re.compile(r"|reset|dump|parsing (?:on|off)|(?:line|bare|escape)(?: .*)?|env [A-Za-z0-9_.-]{1,60} .{0,200}"
                  r"|sym [A-Za-z0-9_$/.-]{1,60} (?:bool [ny]|tristate [nmy]|(?:unknown|string|int|hex) .{0,200})|at [A-Za-z0-9_./-]{1,200} \d{1,9}")


def in_domain(data):
    if len(data) > 200_000:
        return False
    try:
        lines = data.decode("utf-8").split("\n")
    except UnicodeDecodeError:
        return False
    for line in lines:
        if not CHARS.fullmatch(line) or not LINE.fullmatch(line) or line.count("$") > 500:
            return False
        if sum(line.count(c) for c in "()!&|") > 1000:
            return False
    return True
