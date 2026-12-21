"""Runner for kconfiglib-s3-expr: tokenizes, parses, prints and evaluates Kconfig lines. See README.md."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))
import kconfexpr as kc

TYPES = {"unknown": kc.UNKNOWN, "bool": kc.BOOL, "tristate": kc.TRISTATE, "string": kc.STRING, "int": kc.INT, "hex": kc.HEX}
TOKENS = {value: name[3:] for name, value in vars(kc).items() if name.startswith("_T_")}


class Limit(Exception):
    """The script asked for more work than the runner allows."""


class NoValue(Exception):
    """`a := $(a)` on a new variable: upstream fails with an AttributeError."""


class Symbol:
    """A symbol whose type and value are set by the script. An undefined symbol has its name as its value."""

    def __init__(self):
        self.orig_type, self.value = kc.UNKNOWN, None

    @property
    def tri_value(self):
        return "nmy".index(self.value) if self.orig_type in (kc.BOOL, kc.TRISTATE) else 0

    @property
    def str_value(self):
        return self.name if self.value is None else self.value


def bounded_int(text, base=10):
    """int(), with numbers kept well inside 64 bits."""
    if len(text) > 100:
        raise ValueError
    n = int(text, base)
    if abs(n) >= 1 << 62:
        raise ValueError
    return n


# User-defined preprocessor functions, as a kconfigfunctions.py file would supply them
FUNCTIONS = {
    "args": (lambda kconf, *args: "[" + "|".join(args) + "]", 0, None),
    "one": (lambda kconf, name, s: name + 2 * s, 1, 1),
    "one-or-more": (lambda kconf, name, arg, *args: arg + " + " + ",".join(args), 1, None),
    "opt": (lambda kconf, name, *args: "%d:%s" % (len(args), ";".join(args)), 1, 3),
    "location": (lambda kconf, name: "%s:%d" % (kconf.filename, kconf.linenr), 0, 0),
}


def quoted(s):
    return '"' + s.replace("\\", "\\\\").replace("\n", "\\n") + '"'


class Kconfig(kc.Kconfig):
    def __init__(self):
        self.filename, self.linenr, self.loc, self._line = "Kconfig", 0, ("Kconfig", 0), ""
        self.variables, self.env_vars, self.syms, self.const_syms = {}, set(), {}, {}
        self.warn, self.warn_to_stderr, self.warnings = True, False, []
        self._functions = {
            "info": (kc._info_fn, 1, 1),
            "error-if": (kc._error_if_fn, 2, 2),
            "filename": (kc._filename_fn, 0, 0),
            "lineno": (kc._lineno_fn, 0, 0),
            "warning-if": (kc._warning_if_fn, 2, 2),
        }
        self._functions.update(FUNCTIONS)
        self._parsing_kconfigs = True
        self.n = self.m = self.y = None
        self.n, self.m, self.y = (self._lookup_const_sym(name) for name in "nmy")
        for sym in (self.n, self.m, self.y):
            sym.orig_type, sym.value = kc.TRISTATE, sym.name
        self.modules = self._lookup_sym("MODULES")
        self.both, self.either = self.y, self.n
        self.calls = self.depth = self.size = 0

    def _fn_val(self, args):
        """The original, with limits on the work one script can cause."""
        n = sum(map(len, args))
        self.calls += 1
        if self.calls > 5000 or self.depth >= 400 or n > 10000:
            raise Limit
        if args[0] in self.variables:
            if not hasattr(self.variables[args[0]], "value"):
                raise NoValue
            m = len(self.variables[args[0]].value)
            if m > 10000 or m * n > 4000000:
                raise Limit
        self.depth += 1
        res = super()._fn_val(args)
        self.depth -= 1
        self.size += len(res)
        if len(res) > 10000 or self.size > 1000000:
            raise Limit
        return res


def tree(expr):
    """The structure of an expression in prefix notation."""
    if expr.__class__ is not tuple:
        return ("const:" if expr.is_constant else "sym:") + quoted(expr.name)
    return "(" + " ".join([TOKENS[expr[0]]] + [tree(e) for e in expr[1:]]) + ")"


def show_token(token):
    if token is None:
        return "end"
    if token.__class__ is Symbol:
        return tree(token)
    return "text:" + quoted(token) if token.__class__ is str else TOKENS[token]


def show_expr(k, title, expr):
    items = sorted(kc.expr_items(expr), key=lambda s: (s.name, s.is_constant))
    return [
        "%s %s" % (title, tree(expr)),
        "  str " + quoted(kc.expr_str(expr)),
        "  named " + quoted(kc.expr_str(expr, lambda s: "<" + s.name + ">")),
        "  value %d" % kc.expr_value(expr),
        "  items " + " ".join(tree(s) for s in items),
        "  needs " + " ".join(tree(s) for s in items if kc._expr_depends_on(expr, s)),
        "  and " + " ; ".join(tree(e) for e in kc.split_expr(expr, kc.AND)),
        "  or " + " ; ".join(tree(e) for e in kc.split_expr(expr, kc.OR)),
    ]


def statement(k):
    """Parses the tokens of a line the way Kconfiglib's property parser does, for the lines that hold expressions or strings."""
    first = k._tokens[0]
    k._tokens_i = 1
    if first is kc._T_DEPENDS:
        if not k._check_token(kc._T_ON):
            k._parse_error("expected 'on' after 'depends'")
        dep = k._parse_depends()
        k.both, k.either = k._make_and(k.both, dep), k._make_or(k.either, dep)
        return show_expr(k, "dep", dep)
    if first is kc._T_IF:
        return show_expr(k, "if", k._expect_expr_and_eol())
    if first is kc._T_VISIBLE:
        if not k._check_token(kc._T_IF):
            k._parse_error("expected 'if' after 'visible'")
        return show_expr(k, "visible", k._expect_expr_and_eol())
    if first in (kc._T_DEFAULT, kc._T_DEF_BOOL):
        value = k._parse_expr(False)
        return show_expr(k, "default", value) + show_expr(k, "cond", k._parse_cond())
    if first in (kc._T_SELECT, kc._T_IMPLY):
        sym = k._expect_nonconst_sym()
        return ["target " + tree(sym)] + show_expr(k, "cond", k._parse_cond())
    if first is kc._T_RANGE:
        low, high = k._expect_sym(), k._expect_sym()
        return ["range %s %s" % (tree(low), tree(high))] + show_expr(k, "cond", k._parse_cond())
    if first in (kc._T_MENU, kc._T_COMMENT, kc._T_MAINMENU, kc._T_SOURCE, kc._T_CHOICE):
        return ["string " + quoted(k._expect_str_and_eol())]
    return []


def run(k, op, rest):
    if op == "line":
        k.linenr += 1
        k.loc = (k.filename, k.linenr)
        k._tokens = k._tokenize(rest + "\n")
        return ["tokens " + " ".join(show_token(t) for t in k._tokens)] + statement(k)
    if op == "bare":
        k._tokens = k._tokenize(rest)
        return ["tokens " + " ".join(show_token(t) for t in k._tokens)]
    if op == "sym":
        name, type_, value = rest.split(" ", 2)
        sym = k._lookup_sym(name)
        sym.orig_type, sym.value = TYPES[type_], value
        return ["ok"]
    if op == "escape":
        return [quoted(kc.escape(rest)), quoted(kc.unescape(rest)), quoted(kc.unescape(kc.escape(rest)))]
    if op == "at":
        name, line = rest.split(" ")
        k.filename, k.linenr, k.loc = name, int(line), (name, int(line))
        return ["ok"]
    if op == "parsing":
        k._parsing_kconfigs = rest == "on"
        return ["ok"]
    # dump
    return (["syms " + " ".join(quoted(s) for s in k.syms), "consts " + " ".join(quoted(s) for s in k.const_syms)]
            + ["%s %d" % (quoted(repr(v)), v._n_expansions) for v in k.variables.values()]
            + ["env " + " ".join(sorted(k.env_vars)), "both " + tree(k.both), "either " + tree(k.either)])


def main():
    sys.setrecursionlimit(20000)
    kc.Symbol, kc.int, kc._UNAME_RELEASE = Symbol, bounded_int, "6.1.0-rattle"
    out = []
    kc.print = lambda text: out.append("info: " + text)
    os.environ.clear()
    k, alive = Kconfig(), True
    for line in sys.stdin.buffer.read().decode("utf-8").split("\n"):
        op, _, rest = line.partition(" ")
        if op == "reset":
            os.environ.clear()
            k, alive = Kconfig(), True
            out.append("reset")
        elif not op or not alive:
            continue
        elif op == "env":
            name, value = rest.split(" ", 1)
            os.environ[name] = value
        else:
            try:
                result = run(k, op, rest)
            except kc.KconfigError:
                result, alive = ["error: KconfigError %s:%d" % (k.filename, k.linenr)], False
            except (Limit, NoValue) as e:
                result, alive = ["error: " + type(e).__name__], False
            out += k.warnings
            del k.warnings[:]
            out += result
    sys.stdout.buffer.write("".join(s + "\n" for s in out).encode("utf-8"))


if __name__ == "__main__":
    main()
