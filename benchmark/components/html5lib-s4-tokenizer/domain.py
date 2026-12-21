"""The input domain of html5lib-s4-tokenizer, as code. in_domain(data) is True for every input the benchmark may use."""
import re

MAX_BYTES = 1_000_000
MAX_LINES = 2_000
MAX_TEXT = 200_000  # characters in one document, after unescaping
MAX_DIGITS = 4_000
MAX_NUMBER = 2 ** 63 - 1
MAX_WORDS = 10_000  # distinct words in one document: bounds the attributes of a tag, which are compared pairwise

HEADER = re.compile(r"(data|rcdata|rawtext|script|plaintext|cdata) (-|[A-Za-z][A-Za-z0-9]{0,30}) (none|empty|html|foreign) ([01]) ([1-9][0-9]{0,4})\Z")
ESCAPE = re.compile(r"\\(?:([\\nrtf0])|u\{([0-9a-fA-F]{1,6})\})")
SIMPLE = {"\\": "\\", "n": "\n", "r": "\r", "t": "\t", "f": "\f", "0": "\0"}
DECIMAL = re.compile(r"&#([0-9]+)")
HEXADECIMAL = re.compile(r"&#[xX]([0-9a-fA-F]+)")
WORDS = (re.compile(r"[\t\n\f\r />]+"), re.compile(r"[\t\n\f\r />=\"']+"))


def unescape(raw):
    """The document text, or None when an escape is malformed."""
    out, pos = [], 0
    while True:
        k = raw.find("\\", pos)
        if k < 0:
            out.append(raw[pos:])
            return "".join(out)
        m = ESCAPE.match(raw, k)
        if m is None:
            return None
        if m.group(1):
            ch = SIMPLE[m.group(1)]
        else:
            n = int(m.group(2), 16)
            if n > 0x10FFFF:
                return None
            ch = chr(n)
        out.append(raw[pos:k])
        out.append(ch)
        pos = m.end()


def fair_text(text):
    if len(text) > MAX_TEXT:
        return False
    for pattern, base in ((DECIMAL, 10), (HEXADECIMAL, 16)):
        for m in pattern.finditer(text):
            digits = m.group(1)
            if len(digits) > MAX_DIGITS or int(digits, base) > MAX_NUMBER:
                return False
    return len(text) <= MAX_WORDS or all(len(set(pattern.split(text))) <= MAX_WORDS for pattern in WORDS)


def in_domain(data):
    if len(data) > MAX_BYTES:
        return False
    try:
        lines = [line for line in data.decode("utf-8").split("\n") if line]
    except UnicodeDecodeError:
        return False
    if len(lines) > MAX_LINES:
        return False
    for line in lines:
        fields = line.split(" ", 5)
        if len(fields) != 6:
            return False
        m = HEADER.match(" ".join(fields[:5]))
        if m is None or int(m.group(5)) > 20_000:
            return False
        text = unescape(fields[5])
        if text is None or not fair_text(text):
            return False
    return True
