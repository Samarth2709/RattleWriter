"""The input domain of cachetools-s4-full, as code. in_domain(data) is True for every input the benchmark may use."""
import re

INT = r"(?:0|-?[1-9][0-9]*)"
NUMBER = re.compile(INT)
WORD = re.compile(r"'[A-Za-z0-9_]{0,20}|[TFN]|@[0-3]")
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,20}")
B60, B62 = 1 << 60, 1 << 62
MAX_BYTES = 100_000
MAX_LINES = 20_000
MAX_INSERTS = 50_000      # values that may be stored, over the whole script
MAX_WORK = 500_000        # insertions times operations that visit a whole cache
MAX_DO = 40               # actions queued for one operation
KEYS = {"default", "hashkey", "typedkey", "methodkey", "typedmethodkey"}
LOCKS = {"none", "lock", "cond", "both"}
INFOS = {"plain", "info"}
CHOICES = {"first", "last", "mid", "step", "bad", "default"}
TTUS = {"val", "key", "abs"}
TIMERS = {"manual", "auto", "default"}
SIZES = {"unsized", "sized", "subsized", "subdefault"}
MISSING = {"raise", "store", "nostore"}
SLOTS = {"0", "1", "2", "3"}
OBJECTS = {"@0", "@1", "@2", "@3"}
FUNCTIONS = {"f0", "f1", "f2", "f3"}
PLAIN = {f + s for f in FUNCTIONS for s in {""} | OBJECTS}
BOUND = {o + "." + m for o in OBJECTS for m in "abd"} | {"@2.c", "@3.c", "s2.a", "s2.b", "s2.d", "s3.a", "s3.b", "s3.d"}
CLASS = {"B.a", "B.b", "B.d", "D.a", "D.b", "D.c", "D.d"}
TARGETS = PLAIN | BOUND          # have attributes such as cache_key
CALLABLE = TARGETS | CLASS
ERRORS = {"KeyError", "ValueError", "TypeError", "RuntimeError"}
WALKS = {"read", "bump", "add", "del", "clear", "tick", "one"}
MISUSES = {"nocache", "notcallable", "notmethod", "unnamed", "unnamedclass", "starparams", "noparams", "direct", "slots", "slotsuper"}
NESTED = {"call", "info", "cclear", "set", "get", "del", "popitem", "clear", "tick", "bind"}


def number(text, lo=-B60, hi=B60):
    return NUMBER.fullmatch(text) is not None and len(text) < 25 and lo <= int(text) <= hi


def literal(text, depth=0):
    """int | T | F | N | 'word | @object | (literal,...) nested at most three deep"""
    if not text.startswith("("):
        return WORD.fullmatch(text) is not None or number(text)
    if depth == 3 or not text.endswith(")"):
        return False
    items, level, start = [], 0, 1
    for i in range(1, len(text) - 1):
        level += (text[i] == "(") - (text[i] == ")")
        if level < 0:
            return False
        if level == 0 and text[i] == ",":
            items.append(text[start:i])
            start = i + 1
    if level:
        return False
    if len(text) > 2:
        items.append(text[start:-1])
    return all(literal(item, depth + 1) for item in items)


def value(text):
    p = text.split("/")
    return len(p) == 3 and number(p[0]) and number(p[1], -B62, B62) and number(p[2])


def arguments(target, parts):
    names, positional = set(), 0
    for part in parts:
        name, eq, lit = part.partition("=")
        if eq:
            if NAME.fullmatch(name) is None or name in names or not literal(lit):
                return False
            names.add(name)
        elif names or not literal(part):
            return False
        else:
            positional += 1
    if "this" in names:  # the methods' first parameter: only to name the object in a call through the class
        return target in CLASS and positional == 0
    return True


class Script:
    def __init__(self):
        self.inserts = 0
        self.whole = 0
        self.queued = 0
        self.freezes = 0
        self.walks = 0
        self.stacks = 0

    def line(self, parts):
        op, args = parts[0], parts[1:]
        if op == "do":
            self.queued += 1
            return self.queued <= MAX_DO and len(args) > 0 and self.action(args)
        self.queued = 0
        return self.operation(op, args)

    def action(self, parts):
        if parts[0] == "ret":
            return len(parts) == 2 and value(parts[1])
        if parts[0] == "raise":
            return len(parts) == 2 and parts[1] in ERRORS
        if parts[0] == "thread":
            return len(parts) == 2 and parts[1] in SLOTS
        if parts[0] == "try":
            parts = parts[1:]
        return len(parts) > 0 and parts[0] in NESTED and self.operation(parts[0], parts[1:])

    def operation(self, op, args):
        n = len(args)
        if op in ("popitem", "len", "currsize", "clear", "prop", "now", "expire", "raw"):
            return n == 0
        if op in ("state", "drain"):
            self.whole += 1
            return n == 0
        if op == "freeze":
            self.freezes += 1
            return n == 0 and self.freezes <= 1000
        if op == "unfreeze":
            return n == 0
        if op in ("get", "get1", "del", "pop", "popn", "setdefault1", "has"):
            self.inserts += op in ("get", "setdefault1")
            return n == 1 and literal(args[0])
        if op in ("set", "getd", "popd", "setdefault"):
            self.inserts += op in ("set", "setdefault")
            return n == 2 and literal(args[0]) and value(args[1])
        if op == "fill":
            if n != 3 or not number(args[0]) or not number(args[1], 0, MAX_INSERTS) or not value(args[2]):
                return False
            self.inserts += int(args[1])
            return int(args[0]) + int(args[1]) <= B60
        if op == "sizeof":
            return n == 1 and value(args[0])
        if op == "tick":
            return n == 1 and number(args[0], -(1 << 45), 1 << 45)
        if op in ("clock", "expireat"):
            return n == 1 and number(args[0])
        if op in ("copy", "dcopy"):
            self.whole += 1 if op == "copy" else 10
            return n == 1 and args[0] in SLOTS
        if op == "walk":
            self.whole += 1
            self.walks += 1
            return n == 1 and args[0] in WALKS and (args[0] not in ("add", "bump") or self.walks <= 100)
        if op == "use":
            return n == 1 and args[0] in SLOTS
        if op == "new":
            return self.new(args)
        if op == "wrap":
            if n == 5:
                self.stacks += 1
                if self.stacks > 5 or args.pop() not in FUNCTIONS:
                    return False
            return len(args) == 4 and args[0] in FUNCTIONS and args[1] in KEYS and args[2] in LOCKS and args[3] in INFOS
        if op == "fwrap":
            return self.fwrap(args)
        if op in ("take", "params"):
            return n == 1 and args[0] in FUNCTIONS
        if op == "class":
            return n == 3 and args[0] in KEYS and args[1] in LOCKS and args[2] in INFOS
        if op == "bind":
            return n == 2 and args[0] in OBJECTS and args[1] in SLOTS
        if op == "call":
            self.inserts += 2
            return n >= 1 and args[0] in CALLABLE and arguments(args[0], args[1:])
        if op == "calls":
            if n != 3 or args[0] not in TARGETS or not number(args[1]) or not number(args[2], 0, MAX_INSERTS):
                return False
            self.inserts += int(args[2])
            return int(args[1]) + int(args[2]) <= B60
        if op == "key":
            return n >= 1 and args[0] in TARGETS and arguments(args[0], args[1:])
        if op in ("info", "cclear", "attrs"):
            return n == 1 and args[0] in TARGETS
        if op == "misuse":
            return n == 1 and args[0] in MISUSES
        if op == "rename":
            return n == 2 and all(NAME.fullmatch(a) for a in args)
        return False

    def new(self, args):
        if args == ["dict"]:
            return True
        if len(args) != 6:
            return False
        kind, maxsize, param, timer, size, missing = args
        if not number(maxsize, -B60, B62 - 1) or size not in SIZES or missing not in MISSING:
            return False
        if kind in ("base", "fifo", "lfu", "lru"):
            return param == "-" and timer == "-"
        if kind == "rr":
            return param in CHOICES and timer == "-"
        if kind == "ttl":
            return number(param) and timer in TIMERS
        return kind == "tlru" and param in TTUS and timer in TIMERS

    def fwrap(self, args):
        if len(args) != 5 or args[0] not in FUNCTIONS:
            return False
        kind, maxsize, typed, param = args[1:]
        if kind not in ("fifo", "lfu", "lru", "rr", "ttl") or typed not in ("default", "typed", "untyped"):
            return False
        if maxsize == "bare":
            return typed == "default" and param == "-"
        if maxsize not in ("none", "empty") and not number(maxsize, -B60, B62 - 1):
            return False
        if param == "-":
            return True
        if kind == "rr":
            return param in CHOICES
        if kind == "ttl":
            ttl, slash, timer = param.partition("/")
            return slash == "/" and number(ttl) and timer in ("manual", "auto")
        return False


def in_domain(data):
    if len(data) > MAX_BYTES:
        return False
    try:
        lines = [line for line in data.decode("ascii").split("\n") if line]
    except UnicodeDecodeError:
        return False
    if len(lines) > MAX_LINES:
        return False
    script = Script()
    for line in lines:
        if not script.line(line.split(" ")):
            return False
    return script.inserts <= MAX_INSERTS and (script.inserts + 1) * script.whole <= MAX_WORK
