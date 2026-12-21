# jmespath-s4-search

[jmespath.py](https://github.com/jmespath/jmespath.py) at commit `2812594`, the whole engine: lexer, Pratt
parser, tree interpreter and built-in functions. It evaluates JMESPath queries on JSON documents.

## Code under test

`src/jmespath/` is upstream's package, unchanged. Not under test, because the runner never reaches it:

- the function `avg` (its result is a float) and the float entries of the type tables;
- `GraphvizVisitor` and `ParsedResult._render_dot_file`, which print Python `repr` text;
- the parameters of `Options` (another dict class, custom functions);
- message texts of errors (`__str__`, `msg`, `message`), `jmespath.compile`, `Parser.purge`'s thread handling
  and the two `default_visit` methods.

## Input

UTF-8 text, one operation per line. Empty lines are skipped. Lines end with LF; the last LF is optional.

| Line | Meaning |
|---|---|
| `data <JSON>` | make this the current document (it is `null` at the start); prints nothing |
| a JSON string | evaluate the expression it holds on the current document and print the result |
| `show` | print the current document |
| `cache` | print the cache of parsed expressions |
| `purge` | `Parser.purge()`; prints nothing |

    data {"a": [{"b": 1}, {"b": 2}]}
    "a[?b > `1`].b"

## Output

One line per expression: the result as JSON, or an error. An expression reference in a result prints as `{"expref":null}`.

    error: EmptyExpressionError
    error: LexerError <lexer_position> <lexer_value>
    error: ParseError <lex_position> <token_type> <token_value>
    error: IncompleteExpressionError <lex_position> - null
    error: UnknownFunctionError
    error: ArityError <function> <expected> <received>
    error: VariadictArityError <function> <expected> <received>
    error: JMESPathTypeError <function> <actual_type> <expected_types> <value>
    error: TypeError
    error: ValueError

Positions count characters (code points); token values and values are JSON; `<expected_types>` is joined with
commas. `<actual_type>` is what upstream stores in the exception: a JMESPath type name, or, for an element of an array
argument, the name of the Python type (`bool`, `int`, `str`, `list`, `dict`, `NoneType`, `_Expression`).

`TypeError` and `ValueError` are Python's own errors, which upstream lets through: ordering a number
against a string, `contains` on a string with something that is not a string, a later argument of `merge` that is not an object,
`to_number` of an expression reference, and a slice step of 0 (a `ValueError`).

`cache` prints `cache <entries> <expressions>`: the cached expressions as a JSON array, oldest first.

### JSON rules

The original reads literals and quoted identifiers with Python's `json.loads`, and the runner prints values
with `json.dumps`. A port has to match this behaviour:

- Reading is strict JSON: white space is space, TAB, LF and CR; raw control characters (below U+0020)
  inside strings are errors; `\u` takes exactly four hexadecimal digits; a pair of surrogate escapes is
  one character. A text that starts with a byte order mark (U+FEFF) is an error. When an object repeats
  a key, the key keeps its first place and the last value counts. `-0` is the integer 0.
- Printing is compact (`,` and `:` without spaces), keys in insertion order. `"` and `\` are escaped with
  a backslash; LF, CR, TAB, form feed and backspace are `\n`, `\r`, `\t`, `\f`, `\b`; every other
  character outside U+0020 to U+007E is `\uXXXX` in lower-case hexadecimal, as a surrogate pair above U+FFFF.
- A backtick literal that is not JSON is read again as a string, after removing leading white space as
  `str.lstrip()` does: U+0009 to U+000D, U+001C to U+0020, U+0085, U+00A0, U+1680, U+2000 to U+200A,
  U+2028, U+2029, U+202F, U+205F and U+3000.
- `to_string` uses the same compact printing, without sorting keys.

### Other Python behaviour the port has to match

- `==` on arrays and objects is deep and ignores key order, and inside them `0 == false` and `1 == true`.
  `contains` on an array uses the same plain `==` for each element.
- Objects keep insertion order. Setting a key again keeps its place.
- Strings are sequences of code points: `length`, `reverse`, ordering.
- Slices clamp their bounds as Python slices do, for any 64-bit numbers.
- `sort` and `sort_by` are stable; `max_by` and `min_by` return the first of equal elements and evaluate and compare one element at a time.
- `to_number` on a string is Python's `int()`: optional ASCII white space around the number (space, TAB, LF, VT, FF, CR), an
  optional sign, digits, and single underscores between digits. Any other string gives `null`.

## Domain

- At most 1,000,000 bytes of valid UTF-8 in the format above.
- Any expression is allowed, valid or not. Number tokens have at most 4,000 characters; a quoted identifier, raw string or literal
  has at most 100,000 characters.
- All numbers are integers that fit in signed 64 bits: in documents, literals, number tokens and strings given to
  `to_number`. There are no fractions, exponents, `NaN` or `Infinity`, and no string that Python's `float()` accepts and `int()` does not may reach
  `to_number`. The function `avg` is not called. Sums cannot exceed 64 bits (checked by an upper bound), and
  -9223372036854775808 does not occur together with `abs`.
- `to_number` is not combined with `join` in one expression, nor with both `reverse` and `sum`.
- JSON nests at most 500 deep. The nesting weight of an expression is at most 500: every bracket and operator counts 1,
  plus the heaviest bracket inside the same comma-separated part. Long paths `a.b.c.d` and long lists are not limited by it.
- No unpaired surrogates, raw or as an escape.
- The second and later arguments of `merge` are objects, `null`, numbers or booleans, never strings or arrays. The check is made on the
  text: a literal, a `{...}`, another `merge(...)`, or a path whose last name never holds a string or an array.
- An expression that uses `==`, `!=`, `contains` or `to_string` uses expression references (`&a`) only as direct arguments of
  functions other than `not_null`, `to_array` and `to_string`. (Comparing them or printing them would show Python object identity.)
- Results are limited in size, which rules out values that double at every step. `_growth` in domain.py computes an upper bound of the
  length of every intermediate result as JSON text: it is at most 10,000,000, and summed over all tokens of
  all expressions at most 100,000,000.
- The number of `cache` and `show` lines times the size of the input is at most 20,000,000.

[domain.py](domain.py) is the exact definition.
