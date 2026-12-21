"""Runner for kconfiglib-s2-macro: drives the Kconfig preprocessor with a script. See README.md."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))
import preprocessor as kc


class Limit(Exception):
    """The script asked for more work than the runner allows."""


class NoValue(Exception):
    """`a := $(a)` on a new variable: upstream fails with an AttributeError."""


def quoted(s):
    return '"' + s.replace("\\", "\\\\").replace("\n", "\\n") + '"'


# User-defined preprocessor functions, as a kconfigfunctions.py file would supply them
FUNCTIONS = {
    "args": (lambda kconf, *args: "[" + "|".join(args) + "]", 0, None),
    "one": (lambda kconf, name, s: name + 2 * s, 1, 1),
    "one-or-more": (lambda kconf, name, arg, *args: arg + " + " + ",".join(args), 1, None),
    "opt": (lambda kconf, name, *args: "%d:%s" % (len(args), ";".join(args)), 1, 3),
    "location": (lambda kconf, name: "%s:%d" % (kconf.filename, kconf.linenr), 0, 0),
}


class Kconfig(kc.Kconfig):
    def __init__(self):
        self.filename, self.linenr, self.loc, self._line = "Kconfig", 0, ("Kconfig", 0), ""
        self.variables, self.env_vars = {}, set()
        self.warn, self.warn_to_stderr, self.warnings = True, False, []
        self._functions = {
            "info": (kc._info_fn, 1, 1),
            "error-if": (kc._error_if_fn, 2, 2),
            "filename": (kc._filename_fn, 0, 0),
            "lineno": (kc._lineno_fn, 0, 0),
            "warning-if": (kc._warning_if_fn, 2, 2),
        }
        self._functions.update(FUNCTIONS)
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


def run(k, op, rest, end):
    """Runs one command and returns its result."""
    if op == "let":
        k.linenr += 1
        k.loc, k._line = (k.filename, k.linenr), rest + end
        k._parse_assignment(rest + end)
        return "ok"
    if op == "at":
        name, line = rest.split(" ")
        k.filename, k.linenr = name, int(line)
        k.loc = (name, int(line))
        return "ok"
    if op == "str":
        s, i = k._expand_str(rest + end, 0)
        return "%s %s" % (quoted(s[:i]), quoted(s[i:]))
    if op == "name":
        before, _, text = rest.partition("@")
        name, s, i = k._expand_name(before + text + end, len(before))
        return "%s %s %s" % (quoted(name), quoted(s[:i]), quoted(s[i:]))
    if op == "whole":
        return quoted(k._expand_whole(rest, ()))
    if op == "call":
        name, *args = rest.split(",")
        return quoted(k.variables[name].expanded_value_w_args(*args)) if name in k.variables else "undefined"
    if op == "value":
        return quoted(k.variables[rest].expanded_value) if rest in k.variables else "undefined"
    # dump
    lines = ["%s %d" % (quoted(repr(v)), v._n_expansions) for v in k.variables.values()]
    return "\n".join(["vars %d" % len(lines)] + lines + ["env " + " ".join(sorted(k.env_vars))])


def main():
    sys.setrecursionlimit(20000)
    out, k, end, alive = [], Kconfig(), "\n", True
    os.environ.clear()
    kc.print = lambda text: out.append("info: " + text)
    for line in sys.stdin.buffer.read().decode("utf-8").split("\n"):
        op, _, rest = line.partition(" ")
        if op == "reset":
            os.environ.clear()
            k, end, alive = Kconfig(), "\n", True
            out.append("reset")
        elif not op or not alive:
            continue
        elif op == "env":
            name, value = rest.split(" ", 1)
            os.environ[name] = value
        elif op == "newline":
            end = "\n" if rest == "on" else ""
        else:
            try:
                result = run(k, op, rest, end)
            except kc.KconfigError:
                result, alive = "error: KconfigError %s:%d" % (k.filename, k.linenr), False
            except (Limit, NoValue) as e:
                result, alive = "error: " + type(e).__name__, False
            out += k.warnings
            del k.warnings[:]
            out.append(result)
    sys.stdout.buffer.write("".join(s + "\n" for s in out).encode("utf-8"))


if __name__ == "__main__":
    main()
