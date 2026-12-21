"""Runner for jmespath-s4-search: evaluates JMESPath expressions on JSON documents.

See README.md for the input and output format.
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

import jmespath  # noqa: E402
from jmespath import exceptions  # noqa: E402
from jmespath.parser import Parser  # noqa: E402


def expref(value):
    return {"expref": None}  # an expression reference is the only value that is not JSON


def dump(value):
    return json.dumps(value, separators=(",", ":"), default=expref)


def search(expression, data):
    try:
        return dump(jmespath.search(expression, data))
    except exceptions.EmptyExpressionError:
        return "error: EmptyExpressionError"
    except exceptions.UnknownFunctionError:
        return "error: UnknownFunctionError"
    except exceptions.LexerError as e:
        return "error: LexerError %d %s" % (e.lexer_position, dump(e.lexer_value))
    except exceptions.ArityError as e:
        return "error: %s %s %d %d" % (type(e).__name__, e.function_name, e.expected_arity, e.actual_arity)
    except exceptions.JMESPathTypeError as e:
        return "error: JMESPathTypeError %s %s %s %s" % (e.function_name, e.actual_type, ",".join(e.expected_types), dump(e.current_value))
    except exceptions.ParseError as e:
        return "error: %s %d %s %s" % (type(e).__name__, e.lex_position, e.token_type or "-", dump(e.token_value))
    except (TypeError, ValueError) as e:  # raised by Python itself, for example for a slice step of 0
        return "error: " + type(e).__name__


def main():
    sys.setrecursionlimit(20000)  # nesting is bounded by the domain, not by Python's default limit
    data = None
    out = []
    for line in sys.stdin.buffer.read().decode("utf-8").split("\n"):
        if line.startswith("data "):
            data = json.loads(line[5:])
        elif line == "show":
            out.append(dump(data) + "\n")
        elif line == "purge":
            Parser.purge()
        elif line == "cache":
            out.append("cache %d %s\n" % (len(Parser._CACHE), dump([r.expression for r in Parser._CACHE.values()])))
        elif line:
            out.append(search(json.loads(line), data) + "\n")
    sys.stdout.buffer.write("".join(out).encode("ascii"))


if __name__ == "__main__":
    main()
