"""Places to plant one small bug in a source file.

find(src, lang) returns [(line, col, old, new)]. `line` is 1-based, `col` is 0-based, `old` is the
text at that position (it may span lines) and `new` replaces it. The edits cover swapped operators,
constants off by one in both directions, changed characters and strings, removed statements, negated
conditions and dropped early exits. Code that cannot show in a program's output is skipped: comments,
docstrings, type annotations, assertions, messages of raised errors.
"""
import ast
import io
import re
import tokenize

SWAPS = {
    "<": "<=", "<=": "<", ">": ">=", ">=": ">", "==": "!=", "!=": "==",
    "+": "-", "-": "+", "*": "+", "/": "*", "%": "/", "//": "*",
    "<<": ">>", ">>": "<<", "&": "|", "|": "&", "^": "&", "&&": "||", "||": "&&",
    "+=": "-=", "-=": "+=", "*=": "+=", "/=": "*=", "//=": "*=", "%=": "+=",
    "&=": "|=", "|=": "&=", "^=": "|=", "<<=": ">>=", ">>=": "<<=", "++": "--", "--": "++",
}
NAMES = {
    "and": "or", "or": "and", "True": "False", "False": "True", "true": "false", "false": "true",
    "min": "max", "max": "min", "MIN": "MAX", "MAX": "MIN", "any": "all", "all": "any",
    "bisect_left": "bisect_right", "bisect_right": "bisect_left",
}
CALL_NAMES = {"min", "max", "MIN", "MAX", "any", "all", "bisect_left", "bisect_right"}
RUST_METHODS = {  # method calls only: `.is_ge()`
    "is_lt": "is_le", "is_le": "is_lt", "is_gt": "is_ge", "is_ge": "is_gt", "is_some": "is_none", "is_none": "is_some",
    "is_ok": "is_err", "is_err": "is_ok", "eq": "ne", "ne": "eq", "first": "last", "last": "first", "take_while": "skip_while",
}


def find(src, lang):
    sites = _python(src) if lang == "python" else _clike(src, lang)
    return sorted(set(sites))


def offset_of(src, line, col):
    """Absolute position of a 1-based line and 0-based column."""
    pos = 0
    for _ in range(line - 1):
        pos = src.index("\n", pos) + 1
    return pos + col


# ---------------------------------------------------------------- Python

def _bumped(text, octal_c=False):
    """The integer literal off by one, in both directions, in the same notation."""
    t = text.replace("_", "")
    low = t.lower()
    try:
        if low.startswith("0x"):
            n, fmt = int(t, 16), hex
        elif low.startswith("0o"):
            n, fmt = int(t[2:], 8), oct
        elif low.startswith("0b"):
            n, fmt = int(t[2:], 2), bin
        elif octal_c and len(t) > 1 and t[0] == "0" and t.isdigit():
            n, fmt = int(t, 8), (lambda v: "0%o" % v)
        elif t.isdigit():
            n, fmt = int(t), str
        else:
            return []
    except ValueError:
        return []
    return [fmt(n + 1)] + ([fmt(n - 1)] if n > 0 else [])


def _changed_string(value):
    if not value:
        return "x" if isinstance(value, str) else b"x"
    if isinstance(value, bytes):
        return value[:-1] + bytes([(value[-1] + 1) % 256])
    c = ord(value[-1]) + 1
    if c > 0x10FFFF or 0xD800 <= c <= 0xDFFF or 0xD800 <= c - 1 <= 0xDFFF:
        c = ord("x")
    return value[:-1] + chr(c)


DUNDERS = {"__slots__", "__all__", "__version__", "__author__", "__doc__", "__license__"}


def _python(src):
    try:
        tree = ast.parse(src)
        tokens = list(tokenize.generate_tokens(io.StringIO(src).readline))
    except (SyntaxError, ValueError, tokenize.TokenError):
        return []
    lines = src.split("\n")

    def at(line, bytecol):
        s = lines[line - 1]
        return (line, bytecol if s.isascii() else
                len(s.encode("utf-8", "surrogateescape")[:bytecol].decode("utf-8", "ignore")))

    def span(node):
        return at(node.lineno, node.col_offset), at(node.end_lineno, node.end_col_offset)

    def text(a, b):
        if a[0] == b[0]:
            return lines[a[0] - 1][a[1]:b[1]]
        return "\n".join([lines[a[0] - 1][a[1]:]] + lines[a[0]:b[0] - 1] + [lines[b[0] - 1][:b[1]]])

    def callee(node):
        f = node.func
        return f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")

    quiet, no_strings, tests = [], [], set()
    for node in ast.walk(tree):
        for ann in (getattr(node, "annotation", None), getattr(node, "returns", None)):
            if isinstance(ann, ast.AST):
                quiet.append(span(ann))
        if isinstance(node, ast.Assert):
            quiet.append(span(node))
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(isinstance(t, ast.Name) and t.id in DUNDERS for t in targets):
                quiet.append(span(node))
        if isinstance(node, ast.Call) and re.search(r"warn|^log|debug", callee(node)):
            quiet.append(span(node))
        if isinstance(node, (ast.Raise, ast.JoinedStr)):
            no_strings.append(span(node))
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            no_strings.append(span(node))
        if isinstance(node, (ast.If, ast.While, ast.IfExp)):
            tests.add(id(node.test))

    def inside(a, ranges):
        return any(s <= a < e for s, e in ranges)

    out = []

    def add(a, old, new):
        if old != new and not inside(a, quiet):
            out.append((a[0], a[1], old, new))

    prev = None
    for t in tokens:
        if t.type in (tokenize.NL, tokenize.COMMENT):
            continue
        s = t.string
        if t.type == tokenize.OP and s in SWAPS:
            binary = prev is not None and (prev.type in (tokenize.NUMBER, tokenize.STRING) or prev.string in (")", "]", "}")
                                           or (prev.type == tokenize.NAME and prev.string not in
                                               ("return", "in", "and", "or", "not", "lambda", "yield", "print", "else", "if")))
            if s not in ("*", "/") or binary:
                add(t.start, s, "//" if s == "%" else SWAPS[s])
        elif t.type == tokenize.NAME and s in NAMES and s not in CALL_NAMES:
            add(t.start, s, NAMES[s])
        elif t.type == tokenize.NUMBER:
            for new in _bumped(s):
                add(t.start, s, new)
        prev = t
    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AugAssign, ast.Delete, ast.Raise, ast.Break, ast.Continue)) or \
                (isinstance(node, ast.Expr) and isinstance(node.value, (ast.Call, ast.Yield, ast.YieldFrom))):
            a, b = span(node)
            add(a, text(a, b), "pass")
        elif isinstance(node, ast.Return):
            a, b = span(node)
            empty = node.value is None or (isinstance(node.value, ast.Constant) and node.value.value is None)
            add(a, text(a, b), "pass" if empty else "return None")
        conditions = [node.test] if isinstance(node, (ast.If, ast.While, ast.IfExp)) else \
            list(node.ifs) if isinstance(node, ast.comprehension) else []
        for c in conditions:
            a, b = span(c)
            add(a, text(a, b), "(not (%s))" % text(a, b))
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not) and id(node) not in tests:
            a, b = span(node)
            c, d = span(node.operand)
            add(a, text(a, b), "(%s)" % text(c, d))
        if isinstance(node, ast.Compare):
            left = node.left
            for op, right in zip(node.ops, node.comparators):
                new = {ast.In: "not in", ast.NotIn: "in", ast.Is: "is not", ast.IsNot: "is"}.get(type(op))
                if new:
                    gap_a, gap_b = span(left)[1], span(right)[0]
                    m = re.search(r"\b(not\s+in|is\s+not|in|is)\b", text(gap_a, gap_b))
                    if m and gap_a[0] == gap_b[0]:
                        add((gap_a[0], gap_a[1] + m.start()), m.group(0), new)
                left = right
        if isinstance(node, ast.Call):
            f = node.func
            name = callee(node)
            if name in CALL_NAMES:
                _, b = span(f)
                add((b[0], b[1] - len(name)), name, NAMES[name])
        if isinstance(node, ast.Constant) and isinstance(node.value, (str, bytes)):
            a, b = span(node)
            if a[0] == b[0] and not inside(a, no_strings):
                add(a, text(a, b), repr(_changed_string(node.value)))
    good = []
    for line, col, old, new in out:  # drop edits that are not valid Python
        pos = offset_of(src, line, col)
        if src[pos:pos + len(old)] != old:
            continue
        good.append((line, col, old, new))
    return good


def python_first_lines(src):
    """Maps every line of a multi-line statement to its first line, the one coverage reports."""
    out = {}
    try:
        tree = ast.parse(src)
    except (SyntaxError, ValueError):
        return out
    nodes = [n for n in ast.walk(tree) if isinstance(n, ast.stmt)]
    for n in sorted(nodes, key=lambda n: (n.lineno, -(n.end_lineno or n.lineno))):
        body = getattr(n, "body", None) or getattr(n, "cases", None)
        if isinstance(body, list) and body:
            first = getattr(body[0], "lineno", None) or body[0].pattern.lineno
            last = max(n.lineno, first - 1)
        else:
            last = n.end_lineno or n.lineno
        for k in range(n.lineno, last + 1):
            out[k] = n.lineno
    return out


# ---------------------------------------------------------------- C and Rust

CHAR = re.compile(r"'(?:\\(?:x[0-9a-fA-F]{1,2}|[0-7]{1,3}|u\{[0-9a-fA-F]+\}|.)|[^'\\\n])'")
ESCAPES = {"n": 10, "t": 9, "r": 13, "a": 7, "b": 8, "f": 12, "v": 11, "\\": 92, "'": 39, '"': 34, "?": 63}


def _char_value(lit):
    body = lit[1:-1]
    if body[0] != "\\":
        return ord(body) if len(body) == 1 and ord(body) < 127 else None
    if body[1] == "x":
        return int(body[2:], 16)
    if body[1] == "u":
        return None
    if body[1].isdigit():
        return int(body[1:], 8)
    return ESCAPES.get(body[1])


def _mask(src, lang):
    """A same-length copy with comments, literals and directives blanked, and the character literals."""
    out, chars, i, n, fresh = list(src), [], 0, len(src), True

    def blank(a, b, fill=" "):
        for k in range(a, min(b, n)):
            if out[k] != "\n":
                out[k] = fill

    while i < n:
        ch, two = src[i], src[i:i + 2]
        if ch == "\n":
            i, fresh = i + 1, True
            continue
        if two == "//":
            j = src.find("\n", i)
            j = n if j < 0 else j
            blank(i, j)
            i = j
            continue
        if two == "/*":
            depth, j = 1, i + 2
            while j < n and depth:
                if src.startswith("*/", j):
                    depth, j = depth - 1, j + 2
                elif lang == "rust" and src.startswith("/*", j):
                    depth, j = depth + 1, j + 2
                else:
                    j += 1
            blank(i, j)
            i = j
            continue
        if ch == "#" and fresh and lang == "c":
            m = re.compile(r"#[ \t]*define[ \t]+\w+(\([^)\n]*\))?").match(src, i)
            if m:
                blank(i, m.end())
                i, fresh = m.end(), False
                continue
            j = i
            while True:
                k = src.find("\n", j)
                if k < 0:
                    j = n
                    break
                j = k
                if src[k - 1] != "\\":
                    break
                j = k + 1
            blank(i, j)
            i = j
            continue
        if ch == "#" and lang == "rust" and re.compile(r"#!?\[").match(src, i):
            depth, j = 0, i
            while j < n:
                depth += src[j] == "["
                depth -= src[j] == "]"
                j += 1
                if depth == 0 and src[j - 1] == "]":
                    break
            blank(i, j)
            i = j
            continue
        if lang == "rust":
            m = re.compile(r'b?r(#*)"').match(src, i)
            if m and (i == 0 or not (src[i - 1].isalnum() or src[i - 1] == "_")):
                j = src.find('"' + m.group(1), m.end())
                j = n if j < 0 else j + 1 + len(m.group(1))
                blank(i, j, "_")
                out[i], out[min(j, n) - 1] = '"', '"'
                i, fresh = j, False
                continue
        if ch == '"':
            j = i + 1
            while j < n and src[j] != '"':
                j += 2 if src[j] == "\\" else 1
            blank(i + 1, j, "_")
            i, fresh = j + 1, False
            continue
        if ch == "'":
            m = CHAR.match(src, i)
            if m:
                chars.append((i, m.end()))
                blank(i + 1, m.end() - 1, "_")
                out[i] = out[m.end() - 1] = '"'
                i, fresh = m.end(), False
                continue
        if not ch.isspace():
            fresh = False
        i += 1
    return "".join(out), chars


TOKEN = re.compile(
    r"[A-Za-z_]\w*|0[xX][0-9a-fA-F_]+\w*|\d[\w.]*|<<=|>>=|\.\.=|\.\.\.|->|=>|::|&&|\|\||<<|>>|<=|>=|==|!=|\+\+|--|"
    r"\+=|-=|\*=|/=|%=|&=|\|=|\^=|[-+*/%&|^~!<>?]|\"_*\"|\S")
NUMBER = re.compile(r"(0[xX][0-9a-fA-F_]+?|0[bo][0-7_]+?|\d[\d_]*?)([uUlL]+|_?[ui](?:8|16|32|64|128|size))?")
CAST = re.compile(r"\(\s*(?:(?:const|unsigned|signed|struct|long|volatile)\s+)*"
                  r"(?:int|char|short|long|void|float|double|unsigned|signed|bool|size_t|ssize_t|\w+_t|\w+(?=\s*\*))\s*\**\s*\)$")
ASSERT = re.compile(r"\b\w*(?:assert|ASSERT|Assert|panic|Panic|unreachable)\w*!?\s*\(")
DECLARATION = re.compile(
    r"(?:typedef|struct|union|enum|static|const|extern|register|volatile|inline|unsigned|signed|int|char|short|long|"
    r"float|double|void|let|use|pub|fn|mod|impl|type|trait|where|case|default|else|do|for|if|while|switch|match|loop|"
    r"unsafe|size_t|ssize_t|u?int\d+_t)\b|\w+(?:\s+|\s*\*+\s*)\w+\s*(?:=|;|\[|,|\()|\w+\s*:(?!:)|\(void\)\s*\w+\s*;")


def _matching(text, i, limit=6000):
    """Index just past the bracket that closes the one at text[i], or -1."""
    depth = 0
    for j in range(i, min(len(text), i + limit)):
        c = text[j]
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
            if depth == 0:
                return j + 1
    return -1


def _clike(src, lang):
    masked, chars = _mask(src, lang)
    starts = [0]
    for m in re.finditer("\n", src):
        starts.append(m.end())

    def where(pos):
        lo, hi = 0, len(starts)
        while hi - lo > 1:
            mid = (lo + hi) // 2
            lo, hi = (mid, hi) if starts[mid] <= pos else (lo, mid)
        return lo + 1, pos - starts[lo]

    quiet = []
    for m in ASSERT.finditer(masked):
        e = _matching(masked, m.end() - 1)
        if e > 0:
            quiet.append((m.start(), e))
    out = []

    def add(pos, old, new):
        if old != new and not any(a <= pos < b for a, b in quiet):
            line, col = where(pos)
            out.append((line, col, old, new))

    for a, b in chars:
        v = _char_value(src[a:b])
        if v is not None:
            for w in (v + 1, v - 1):
                if 0 <= w <= 127:
                    add(a, src[a:b], "'\\x%02x'" % w)

    prev_tok, prev_end = "", 0
    for m in TOKEN.finditer(masked):
        t, i, j = m.group(0), m.start(), m.end()
        before, after = masked[i - 1:i], masked[j:j + 1]
        spaced = before.isspace() and after.isspace()
        operand = bool(re.fullmatch(r"\w+|[)\]]|\"_*\"", prev_tok)) and prev_tok not in ("return", "case", "in", "if", "else", "match")
        if operand and prev_tok == ")" and not spaced and CAST.search(masked[max(0, prev_end - 60):prev_end]):
            operand = False
        if t[0].isdigit():
            nm = NUMBER.fullmatch(t)
            if nm:
                for new in _bumped(nm.group(1), octal_c=lang == "c"):
                    add(i, t, new + (nm.group(2) or ""))
        elif t in NAMES:
            if t in ("true", "false"):
                add(i, t, NAMES[t])
            elif t in CALL_NAMES and after == "(" and t not in ("any", "all"):
                add(i, t, NAMES[t])
        elif lang == "rust" and t in RUST_METHODS and prev_tok == "." and after == "(":
            add(i, t, RUST_METHODS[t])
        elif t == "!" and not (lang == "rust" and re.match(r"\w", before or " ")):
            add(i, t, " ")
        elif t == "~":
            add(i, t, " ")
        elif t == "?" and lang == "c":
            add(i, t, "&& 0 ?")
            add(i, t, "|| 1 ?")
        elif t in SWAPS:
            if lang == "rust":
                ok = spaced
            elif t in ("&", "*"):
                ok = operand and (spaced or t == "&" or prev_tok in (")", "]") or prev_tok[:1].isdigit())
            elif t in ("<", ">", "|", "^", "/", "%", "<<", ">>"):
                ok = operand
            else:
                ok = True
            if ok:
                add(i, t, SWAPS[t])
        prev_tok, prev_end = t, j

    # Conditions.
    for m in re.finditer(r"\b(if|while)\b", masked):
        i = m.end()
        if lang == "c":
            p = re.compile(r"\s*\(").match(masked, i)
            e = _matching(masked, p.end() - 1) if p else -1
            if e > 0 and masked[p.end():e - 1].strip():
                add(p.end(), src[p.end():e - 1], "!(%s)" % src[p.end():e - 1])
            continue
        depth, k = 0, i
        while k < len(masked):
            c = masked[k]
            if depth == 0 and (c == "{" or masked.startswith("=>", k)):
                break
            depth += c in "([{"
            depth -= c in ")]}"
            if depth < 0 or c == ";":
                k = -1
                break
            k += 1
        if 0 < k < len(masked):
            a = i + len(masked[i:k]) - len(masked[i:k].lstrip())
            b = i + len(masked[i:k].rstrip())
            if b > a and not re.search(r"\blet\b", masked[a:b]):
                add(a, src[a:b], "!(%s)" % src[a:b])

    # Statements: one that starts a line, up to its semicolon.
    last = ";"
    mlines = masked.split("\n")
    for n, body in enumerate(mlines):
        code = body.strip()
        if not code:
            continue
        starts_statement = last[-1] in ";{}:)" or last.endswith(("else", "do"))
        last = code
        if lang == "c" and src[starts[n]:starts[n] + len(body)].lstrip().startswith("#"):
            continue  # a macro body: its operators and constants are covered above
        if not starts_statement or not re.match(r"[A-Za-z_*(+-]", code):
            continue
        a = starts[n] + len(body) - len(body.lstrip())
        depth, k = 0, a
        while k < len(masked) and k < a + 2000:
            c = masked[k]
            if c == ";" and depth == 0:
                break
            if c == "{" and depth == 0:
                k = -1
                break
            depth += c in "([{"
            depth -= c in ")]}"
            if depth < 0:
                k = -1
                break
            k += 1
        if k <= 0 or k >= len(masked) or masked[k] != ";":
            continue
        stmt = masked[a:k + 1]
        if re.match(r"(return|break|continue|goto)\b", stmt):
            if lang == "c" and stmt.startswith("return") and re.compile(r"\s*\n\}").match(masked, k + 1):
                continue  # the last statement of a function
            add(a, src[a:k + 1], ";" if lang == "c" else "{}")
        elif not DECLARATION.match(stmt) and ("=" in stmt or "(" in stmt or "++" in stmt or "--" in stmt):
            add(a, src[a:k + 1], ";" if lang == "c" else "{}")
    return out
