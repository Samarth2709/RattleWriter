"""Runner for html5lib-s4-tokenizer: tokenizes one document per input line.

See README.md for the input and output format.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "deps"))
sys.path.insert(0, os.path.join(HERE, "src"))

from html5lib._inputstream import HTMLUnicodeInputStream  # noqa: E402
from html5lib._tokenizer import HTMLTokenizer  # noqa: E402
from html5lib.constants import namespaces, tokenTypes  # noqa: E402

ESCAPES = {"\\": "\\", "n": "\n", "r": "\r", "t": "\t", "f": "\f", "0": "\0"}
TYPE_NAMES = {value: name for name, value in tokenTypes.items()}

# The tokenizer states the tree builder selects after these start tags.
CONTENT_STATES = {
    "title": "rcdataState", "textarea": "rcdataState",
    "style": "rawtextState", "xmp": "rawtextState", "iframe": "rawtextState",
    "noembed": "rawtextState", "noframes": "rawtextState",
    "script": "scriptDataState", "plaintext": "plaintextState",
}
STATES = {
    "data": "dataState", "rcdata": "rcdataState", "rawtext": "rawtextState",
    "script": "scriptDataState", "plaintext": "plaintextState", "cdata": "cdataSectionState",
}


class StubElement:
    def __init__(self, namespace):
        self.namespace = namespace


class StubTree:
    defaultNamespace = namespaces["html"]

    def __init__(self, open_elements):
        self.openElements = open_elements


class StubParser:
    """The part of HTMLParser that the tokenizer reads: is the current node a foreign element?"""

    def __init__(self, open_elements):
        self.tree = StubTree(open_elements)


def make_parser(kind):
    if kind == "none":
        return None
    if kind == "empty":
        return StubParser([])
    html, svg = StubElement(namespaces["html"]), StubElement(namespaces["svg"])
    return StubParser([svg, html] if kind == "html" else [html, svg])


def unescape(raw):
    out = []
    i = 0
    n = len(raw)
    while i < n:
        ch = raw[i]
        if ch != "\\":
            out.append(ch)
            i += 1
        elif raw[i + 1] == "u":
            end = raw.index("}", i)
            out.append(chr(int(raw[i + 3:end], 16)))
            i = end + 1
        else:
            out.append(ESCAPES[raw[i + 1]])
            i += 2
    return "".join(out)


def quote(text):
    if text is None:
        return "-"
    out = []
    for ch in text:
        if ch == '"' or ch == "\\":
            out.append("\\" + ch)
        elif " " <= ch <= "~":
            out.append(ch)
        else:
            out.append("\\u{%x}" % ord(ch))
    return '"' + "".join(out) + '"'


def show(token):
    name = TYPE_NAMES[token["type"]]
    if name == "ParseError":
        line = "ParseError " + token["data"]
        for key, value in sorted(token.get("datavars", {}).items()):
            line += " %s=%s" % (key, "%d" % value if isinstance(value, int) else quote(value))
        return line
    if name == "Doctype":
        return "Doctype %s %s %s correct=%d" % (
            quote(token["name"]), quote(token["publicId"]), quote(token["systemId"]), token["correct"])
    if name in ("StartTag", "EndTag"):
        attrs = token["data"].items() if name == "StartTag" else token["data"]
        return "%s %s%s%s" % (name, quote(token["name"]), " /" if token["selfClosing"] else "",
                              "".join(" %s=%s" % (quote(k), quote(v)) for k, v in attrs))
    return "%s %s" % (name, quote(token["data"]))


def tokenize(line, out):
    state, last, parser, follow, chunk, raw = line.split(" ", 5)
    HTMLUnicodeInputStream._defaultChunkSize = int(chunk)
    tokenizer = HTMLTokenizer(unescape(raw), parser=make_parser(parser))
    tokenizer.state = getattr(tokenizer, STATES[state])
    if last != "-":
        tokenizer.currentToken = {"type": tokenTypes["StartTag"], "name": last}
    for token in tokenizer:
        row, col = tokenizer.stream.position()
        out.append("%d:%d %s\n" % (row, col, show(token)))
        if follow == "1" and token["type"] == tokenTypes["StartTag"] and token["name"] in CONTENT_STATES:
            tokenizer.state = getattr(tokenizer, CONTENT_STATES[token["name"]])
    row, col = tokenizer.stream.position()
    out.append("%d:%d end errors=%d\n" % (row, col, len(tokenizer.stream.errors)))


def main():
    out = []
    for line in sys.stdin.buffer.read().decode("utf-8").split("\n"):
        if line:
            tokenize(line, out)
    sys.stdout.buffer.write("".join(out).encode("ascii"))


if __name__ == "__main__":
    main()
