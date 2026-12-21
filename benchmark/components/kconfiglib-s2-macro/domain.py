"""The input domain of kconfiglib-s2-macro, as code. in_domain(data) is True for every input the benchmark may use."""
import re

TEXT = r"[\t -~→漢！😀]*"
LINE = re.compile(
    r"|reset|dump|newline (?:on|off)|(?:let|whole|call|value) %s|str [\"']%s|env [A-Za-z0-9_.-]{1,60} %s|name [^@\n]*@%s|at [A-Za-z0-9_./-]{1,200} \d{1,9}"
    % (TEXT, TEXT, TEXT, TEXT))
CHARS = re.compile(TEXT)


def in_domain(data):
    if len(data) > 200_000:
        return False
    try:
        lines = data.decode("utf-8").split("\n")
    except UnicodeDecodeError:
        return False
    for line in lines:
        if not CHARS.fullmatch(line) or not LINE.fullmatch(line) or line.count("$(") > 1000:
            return False
    return True
