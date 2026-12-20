"""Runner for html5lib-s2-entities: one character reference per input line.

See README.md for the input and output format.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "deps"))
sys.path.insert(0, os.path.join(HERE, "src"))

from html5lib._tokenizer import HTMLTokenizer  # noqa: E402

ESCAPES = {"\\": "\\", "n": "\n", "r": "\r", "t": "\t", "f": "\f", "0": "\0"}
ATTR_QUOTES = {"q": '"', "s": "'", "u": ">"}


class Stream:
    """Minimal character stream used by consumeEntity and consumeNumberEntity."""

    def __init__(self, text):
        self.text = text
        self.pos = 0
        self.buf = []

    def char(self):
        if self.buf:
            return self.buf.pop()
        if self.pos == len(self.text):
            return None
        self.pos += 1
        return self.text[self.pos - 1]

    def unget(self, char):
        if char is not None:
            self.buf.append(char)

    def remaining(self):
        return "".join(reversed(self.buf)) + self.text[self.pos:]


def unescape(raw):
    out = []
    i = 0
    n = len(raw)
    while i < n:
        ch = raw[i]
        if ch == "\\":
            out.append(ESCAPES[raw[i + 1]])
            i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def code_points(text):
    return ",".join("%x" % ord(c) for c in text)


def call(mode, text):
    tokenizer = HTMLTokenizer()
    tokenizer.stream = Stream(text)
    tokenizer.tokenQueue = []
    out = []
    if mode == "d":
        tokenizer.consumeEntity()
    else:
        tokenizer.currentToken = {"data": [["a", "x"], ["b", "y"], ["c", "z"]]}
        tokenizer.processEntityInAttribute(ATTR_QUOTES[mode])
        out.append("attr=" + code_points(tokenizer.currentToken["data"][2][1]))
    for token in tokenizer.tokenQueue:
        t = token["type"]
        if t == 7:
            item = "7:%s" % token["data"]
            if "datavars" in token:
                item += ":%d" % token["datavars"]["charAsInt"]
            out.append(item)
        else:
            out.append("%d:%s" % (t, code_points(token["data"])))
    rest = tokenizer.stream.remaining()
    if rest:
        out.append("rest=" + code_points(rest))
    return " ".join(out)


def main():
    out = []
    for line in sys.stdin.buffer.read().decode("utf-8").split("\n"):
        if line:
            out.append(call(line[0], unescape(line[2:])) + "\n")
    sys.stdout.buffer.write("".join(out).encode("ascii"))


if __name__ == "__main__":
    main()
