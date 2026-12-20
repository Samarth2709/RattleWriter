"""Runner for html5lib-s1-numeric-entity: one numeric character reference per input line.

See README.md for the input and output format.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

from html5lib._tokenizer import HTMLTokenizer  # noqa: E402


class Stream:
    """The part of html5lib's input stream the method uses: read a character, or put the last one back."""

    def __init__(self, text):
        self.text = text
        self.pos = 0

    def char(self):
        if self.pos == len(self.text):
            return None
        self.pos += 1
        return self.text[self.pos - 1]

    def unget(self, char):
        if char is not None:
            self.pos -= 1


def code_points(text):
    return ",".join("%x" % ord(c) for c in text)


def call(base, text):
    tokenizer = HTMLTokenizer()
    tokenizer.stream = Stream(text)
    tokenizer.tokenQueue = []
    out = [code_points(tokenizer.consumeNumberEntity(base == "x"))]
    for token in tokenizer.tokenQueue:
        out.append("%d:%s" % (token["type"], token["data"]))
        if "datavars" in token:
            out[-1] += ":%d" % token["datavars"]["charAsInt"]
    rest = text[tokenizer.stream.pos:]
    if rest:
        out.append("rest=" + code_points(rest))
    return " ".join(out)


def main():
    out = []
    for line in sys.stdin.buffer.read().decode("utf-8").split("\n"):
        if line:
            out.append(call(line[0], line[2:]) + "\n")
    sys.stdout.buffer.write("".join(out).encode("ascii"))


if __name__ == "__main__":
    main()
