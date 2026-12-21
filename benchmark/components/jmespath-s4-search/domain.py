"""The input domain of jmespath-s4-search, as code. in_domain(data) is True for every input the benchmark may use."""
import json

MAX_BYTES = 1_000_000
MAX_DEPTH = 500
MAX_DIGITS = 4_000
MAX_QUOTED = 100_000
INT_MIN, INT_MAX = -(1 << 63), (1 << 63) - 1
DIGITS = frozenset("0123456789")
LETTERS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_")
TWO = frozenset(("[]", "[?", "||", "&&", "<=", ">=", "!=", "=="))
ONE = frozenset(".*],:@(){}[|&<>!")
MAX_WEIGHT = 500
MAX_CACHE_OUTPUT = 20_000_000
OPERATORS = frozenset(("*", "[]", "|", "||", "&&", "&", "!", "==", "!=", "<", "<=", ">", ">="))
MAX_RESULT = 10_000_000
MAX_WORK = 100_000_000
EXPREF_CALLS = frozenset(("map", "sort_by", "min_by", "max_by"))
EXPREF_LEAKS = frozenset(("not_null", "to_array", "to_string"))
STARTS = frozenset(("id", "quoted", "raw", "literal", "number", "@", "*", "(", "{", "!", "&"))
ENDS = frozenset(("id", "quoted", "raw", "literal", "number", "@", "*", "[]", ")", "]", "}"))


class OutOfDomain(Exception):
    pass


def _refuse(text):
    raise OutOfDomain


def _integer(text):
    if len(text) > 20 or not INT_MIN <= int(text) <= INT_MAX:
        raise OutOfDomain
    return int(text)


def _no_surrogates(text):
    if any("\ud800" <= c <= "\udfff" for c in text):
        raise OutOfDomain


def _depth(text):
    """The deepest nesting of brackets outside strings."""
    depth = deepest = i = 0
    while i < len(text):
        c = text[i]
        if c == '"':
            i += 1
            while i < len(text) and text[i] != '"':
                i += 2 if text[i] == "\\" else 1
        elif c in "[{":
            depth += 1
            deepest = max(deepest, depth)
        elif c in "]}":
            depth -= 1
        i += 1
    return deepest


def _load(text):
    """The JSON value of `text`; raises ValueError when it is not JSON and OutOfDomain when it is not allowed."""
    if _depth(text) > MAX_DEPTH:
        raise OutOfDomain
    value = json.loads(text, parse_float=_refuse, parse_constant=_refuse, parse_int=_integer)
    todo = [value]
    while todo:
        v = todo.pop()
        if isinstance(v, str):
            _no_surrogates(v)
        elif isinstance(v, list):
            todo.extend(v)
        elif isinstance(v, dict):
            todo.extend(v)
            todo.extend(v.values())
    return value


def _literal(body):
    """The value of a backtick literal, the way the lexer reads it; raises ValueError when the lexer rejects it."""
    text = body.replace("\\`", "`")
    try:
        return _load(text)
    except ValueError:
        return _load('"%s"' % text.lstrip())


def _tokens(text):
    """The tokens of an expression as [(kind, value)], as far as the lexer could get.

    Kinds: "id", "quoted", "raw", "literal", "number", or the operator itself.
    """
    _no_surrogates(text)
    out, i, n = [], 0, len(text)
    while i < n:
        c, j = text[i], i + 1
        if c in "\"'`":
            while j < n and text[j] != c:
                j += 2 if text[j] == "\\" else 1
            if min(j, n) - i > MAX_QUOTED:
                raise OutOfDomain
            if j >= n:
                return out  # unclosed: the lexer stops here
            body, j = text[i + 1:j], j + 1
            try:
                if c == '"':
                    out.append(("quoted", _load('"' + body + '"')))
                elif c == "`":
                    out.append(("literal", _literal(body)))
                else:
                    out.append(("raw", body.replace("\\'", "'")))
            except ValueError:
                return out
        elif c in LETTERS:
            while j < n and (text[j] in LETTERS or text[j] in DIGITS):
                j += 1
            out.append(("id", text[i:j]))
        elif c in DIGITS or c == "-":
            while j < n and text[j] in DIGITS:
                j += 1
            if text[i:j] == "-":
                return out
            if j - i > MAX_DIGITS or not INT_MIN <= int(text[i:j]) <= INT_MAX:
                raise OutOfDomain
            out.append(("number", int(text[i:j])))
        elif c not in " \t\r\n":
            if text[i:i + 2] in TWO:
                j = i + 2
            elif c not in ONE:
                return out
            out.append((text[i:j], None))
        i = j
    return out


def _weight(tokens):
    """The nesting weight of an expression: a bound on how deep its syntax tree can be.

    Every bracket and operator counts 1, plus the heaviest bracket inside the same part. A part ends at a
    comma. A dot counts too, except in a plain path: the second dot of `a.b.c` adds nothing.
    """
    stack = [[0, 0, 0]]  # for each open bracket: operators in this part, heaviest bracket in this part, heaviest part

    def end_part():
        top = stack[-1]
        top[2] = max(top[2], top[0] + top[1])
        top[0] = top[1] = 0
        return top[2]

    for k, (kind, _) in enumerate(tokens):
        if kind in ("(", "[", "{", "[?"):
            stack.append([0, 0, 0])
        elif kind == ",":
            end_part()
        elif kind in (")", "]", "}") and len(stack) > 1:
            weight = end_part()
            stack.pop()
            stack[-1][0] += 1
            stack[-1][1] = max(stack[-1][1], weight)
        elif kind in OPERATORS:
            stack[-1][0] += 1
        elif kind == "." and not (k > 1 and tokens[k - 1][0] in ("id", "quoted") and tokens[k - 2][0] == "."):
            stack[-1][0] += 1
    while len(stack) > 1:
        weight = end_part()
        stack.pop()
        stack[-1][0] += 1
        stack[-1][1] = max(stack[-1][1], weight)
    return end_part()


class Facts:
    """What the rules below need to know about the JSON values of a document or an expression."""

    def __init__(self, values, size):
        self.size = size  # length of the text
        self.strings, self.integers = set(), []
        self.uneven = set()  # keys that hold a string or an array somewhere
        todo = list(values)
        while todo:
            v = todo.pop()
            if isinstance(v, str):
                self.strings.add(v)
            elif isinstance(v, bool) or v is None:
                pass
            elif isinstance(v, int):
                self.integers.append(v)
            elif isinstance(v, list):
                todo.extend(v)
            else:
                self.strings.update(v)
                self.uneven.update(k for k, x in v.items() if isinstance(x, (str, list)))
                todo.extend(v.values())
        self.magnitude = sum(abs(v) for v in self.integers)


def _numeric(text, lowest):
    """The integer that to_number makes of a string, or None; OutOfDomain for anything else Python's int and float accept."""
    try:
        value = int(text)
    except ValueError:
        try:
            float(text)
        except ValueError:
            return None
        raise OutOfDomain
    if not text.isascii() or not lowest <= value <= INT_MAX:
        raise OutOfDomain
    return value


def _separated(tokens):
    """The tokens with a comma wherever the parser accepts a missing one between two arguments or pairs."""
    out = []
    for token in tokens:
        if out and token[0] in STARTS and out[-1][0] in ENDS and not (token[0] == "(" and out[-1][0] in ("id", "quoted")):
            out.append((",", None))
        out.append(token)
    return out


def _calls(tokens):
    """[(function name, [tokens of each comma-separated argument])] of every call, inner calls first."""
    out, stack = [], []
    for k, token in enumerate(tokens):
        kind = token[0]
        if kind in (")", "]", "}") and stack:
            name, parts = stack.pop()
            if kind == ")" and name:
                out.append((name, parts))
        if kind == "," and stack:
            stack[-1][1].append([])
        else:
            for _, parts in stack:
                parts[-1].append(token)
        if kind in ("(", "[", "{", "[?"):
            stack.append((tokens[k - 1][1] if kind == "(" and k and tokens[k - 1][0] == "id" else "", [[]]))
    return out


def _closes_at_end(part):
    """True when the bracket that opens first in `part` closes with its last token."""
    depth = 0
    for k, (kind, _) in enumerate(part):
        if kind in ("(", "[", "{", "[?"):
            depth += 1
        elif kind in (")", "]", "}"):
            depth -= 1
            if depth == 0:
                return k == len(part) - 1
    return False


def _object_argument(part, uneven):
    """True for a later argument of merge() that can only be an object, null, a number or a boolean."""
    if not part:
        return True
    kinds = [kind for kind, _ in part]
    if kinds == ["literal"]:
        return not isinstance(part[0][1], (str, list))
    if kinds[0] == "{" or (part[0] == ("id", "merge") and kinds[1:2] == ["("]):
        return _closes_at_end(part)
    return (len(part) % 2 == 1 and all(kind in ("id", "quoted") for kind in kinds[::2]) and set(kinds[1::2]) <= {"."}
            and part[-1][1] not in uneven)


def _array_first(tokens):
    """The tokens with the two arguments of every map() call exchanged, so that the array comes first."""
    stack = [["", [[]]]]
    for k, token in enumerate(tokens):
        kind = token[0]
        if kind in ("(", "[", "{", "[?"):
            stack[-1][1][-1].append(token)
            stack.append([tokens[k - 1][1] if kind == "(" and k and tokens[k - 1][0] == "id" else "", [[]]])
        elif kind == ",":
            stack[-1][1].append([])
        else:
            if kind in (")", "]", "}") and len(stack) > 1:
                _join_parts(stack)
            stack[-1][1][-1].append(token)
    while len(stack) > 1:
        _join_parts(stack)
    return _with_commas(stack[0][1])


def _with_commas(parts):
    out = parts[0]
    for part in parts[1:]:
        out.append((",", None))
        out.extend(part)
    return out


def _join_parts(stack):
    name, parts = stack.pop()
    if name == "map" and len(parts) == 2:
        parts.reverse()
    stack[-1][1][-1].extend(_with_commas(parts))


class Group:
    """One open bracket during _growth."""

    def __init__(self, kind, name, size, count):
        self.kind, self.name = kind, name
        self.size, self.count = size, count      # all values this group is applied to: total size, number
        self.parts, self.keys, self.plain = [], 0, True
        self.first = None                        # length of the first argument when it is a lone literal
        self.begin()

    def begin(self):                             # a new argument or element
        self.stage, self.stage_count, self.done = self.size, self.count, 0
        self.chain()

    def chain(self):                             # a new operand
        self.now, self.now_count = self.stage, self.stage_count

    def end(self):
        self.parts.append(self.done + self.now)
        if self.name in EXPREF_CALLS and len(self.parts) == 1:  # the expression is applied to the elements
            self.size, self.count = self.parts[0], self.count + self.parts[0]
        self.begin()


def _growth(tokens, size, literal_size, limit):
    """The work an expression can take: the sum over its tokens of an upper bound of the size of the value at hand.

    The size of a value is the length of its JSON text, or whatever `literal_size` measures. Raises OutOfDomain
    when the bound of any intermediate result passes the limit.
    """
    work = 0

    stack = [Group("", "", size, 1)]
    last = ""
    for k, (kind, value) in enumerate(tokens):
        top = stack[-1]
        if kind in (")", "]", "}") and len(stack) > 1:
            top.end()
            stack.pop()
            under, total = stack[-1], sum(top.parts)
            if top.kind == "[?" or (top.kind == "[" and top.plain):
                under.now_count += under.now
            elif top.kind != "(":
                under.now = total + (top.keys + 4 * len(top.parts)) * under.now_count
            elif top.name == "join" and len(top.parts) > 1:
                under.now = (top.first or top.parts[0]) * top.parts[1] + total + 20 * under.now_count
            elif top.name == "map" and len(top.parts) > 1:
                under.now = top.parts[1] + 4 * under.now_count
            elif top.name:
                under.now = (2 if top.name == "to_string" else 1) * total + 20 * under.now_count
            else:
                under.now = total
            top = under
        elif kind == "(" or kind in ("[", "{", "[?"):
            name = tokens[k - 1][1] if kind == "(" and last == "id" else ""
            top.plain = False
            count = top.now_count + (top.now if kind == "[?" else 0)
            stack.append(Group(kind, name, top.now, count))
        elif kind == ",":
            top.end()
        elif kind == "|":
            top.stage, top.done = top.done + top.now, 0
            top.chain()
        elif kind in ("||", "&&", "==", "!=", "<", "<=", ">", ">="):
            top.done += top.now
            top.chain()
        elif kind == ":":
            if k and tokens[k - 1][0] in ("id", "quoted"):
                top.keys += len(tokens[k - 1][1]) + 4
                top.plain = False
            top.chain()
        elif kind in ("raw", "literal"):
            top.now = literal_size(value) * top.now_count
            if not top.parts and len(tokens) > k + 1 and tokens[k + 1][0] == "," and last == "(":
                top.first = literal_size(value) + 1
        elif kind in ("*", "[]"):
            top.now_count += top.now
        if kind not in ("number", ":", "*", "[", "]"):
            stack[-1].plain = stack[-1].plain and kind in ("[", "[?", "(", "{")
        if max(top.now, top.done) > limit:
            raise OutOfDomain
        work += top.now + 1
        last = kind
    return work


def _text_size(value):
    return len(json.dumps(value))


def _text_and_number_size(value):
    facts = Facts([value], 0)
    return len(json.dumps(value)) + facts.magnitude + sum(int(s) if s.isdigit() and s.isascii() else 0 for s in facts.strings)


def _check_search(tokens, data):
    """Raises OutOfDomain when the expression may not be evaluated on a document with these facts. Returns the work."""
    tokens = _separated(tokens)
    calls = _calls(tokens)
    names = {name for name, _ in calls}
    kinds = {kind for kind, _ in tokens}
    keys = {tokens[k][1] for k in range(len(tokens) - 1) if tokens[k][0] in ("id", "quoted") and tokens[k + 1][0] == ":"}
    own = Facts([value for kind, value in tokens if kind in ("literal", "raw")] + list(keys), 0)
    integers, strings = data.integers + own.integers, data.strings | own.strings
    lowest = INT_MIN + 1 if "abs" in names else INT_MIN
    if "avg" in names or (integers and min(integers) < lowest):
        raise OutOfDomain
    magnitude = data.size + data.magnitude
    if "to_number" in names:
        if "join" in names or {"reverse", "sum"} <= names:
            raise OutOfDomain
        numbers = [_numeric(s, lowest) for s in strings]
        magnitude += sum(abs(v) for v in numbers if v is not None)
        if "reverse" in names:
            for text in [s[::-1] for s in strings] + [str(abs(v))[::-1] for v in integers]:
                _numeric(text, lowest)
    for name, parts in calls:
        if name == "merge" and not all(_object_argument(part, data.uneven | own.uneven | keys) for part in parts[1:]):
            raise OutOfDomain
    if "&" in kinds and ({"==", "!="} & kinds or {"contains", "to_string"} & names):
        allowed = sum(1 for name, parts in calls if name not in EXPREF_LEAKS for part in parts if part and part[0][0] == "&")
        if allowed != sum(1 for kind, _ in tokens if kind == "&"):
            raise OutOfDomain
    ordered = _array_first(tokens)
    if "sum" in names:
        _growth(ordered, magnitude, _text_and_number_size, 1 << 62)
    return _growth(ordered, data.size, _text_size, MAX_RESULT)


def in_domain(data):
    if len(data) > MAX_BYTES:
        return False
    dumps = work = 0
    document = Facts([None], 4)
    try:
        for line in data.decode("utf-8").split("\n"):
            if line.startswith("data "):
                value = _load(line[5:])
                document = Facts([value], _text_size(value))
            elif line in ("cache", "show"):
                dumps += 1
            elif line and line != "purge":
                expression = _load(line)
                if not isinstance(expression, str):
                    return False
                tokens = _tokens(expression)
                if _weight(tokens) > MAX_WEIGHT:
                    return False
                work += _check_search(tokens, document)
                if work > MAX_WORK:
                    return False
    except (ValueError, OutOfDomain):
        return False
    return dumps * len(data) <= MAX_CACHE_OUTPUT
