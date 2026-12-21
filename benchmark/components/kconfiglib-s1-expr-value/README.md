# kconfiglib-s1-expr-value

## What it does

`expr_value()` from Kconfiglib (`kconfiglib.py`, commit `b8535af53f0650a69e52db4bf8585c09d55852e7`), with its
helpers `_strcmp()` and `_sym_to_num()`. It evaluates a Kconfig expression to a tristate value:
0 (`n`), 1 (`m`) or 2 (`y`). `&&` is the minimum and `||` the maximum, both with short-circuit evaluation;
`!` is `2 - x`. A comparison is textual when both operands are string symbols. Otherwise both operands are
converted to numbers, and when one of them is not a number the comparison is textual as well.

`src/expr_value.py` holds the three functions and the constants they use. An expression is a symbol or a nested tuple
`(op, left, right)` / `(NOT, operand)`, as in Kconfiglib.

The runner supplies symbols with a fixed type and value. `str_value` is the text given in the script.
`tri_value` is 0, 1 or 2 for a bool or tristate symbol and 0 for every other type. In Kconfiglib
reading either one can trigger a calculation and a warning, so the runner records every read, in order.

Numbers are converted by Python's `int(text, base)` with base 10 for `int`, 16 for `hex` and 0 for `string` and
`unknown` symbols. Its rules: white space around the number is ignored; an optional sign; digits with
single underscores allowed between digits and after a prefix; base 16 allows a `0x`/`0X` prefix; base 0
takes the base from the prefix `0x`, `0o` or `0b` (either case), is decimal without a prefix, and then
rejects leading zeros unless the number is zero. Anything else is a `ValueError`, which `expr_value()` catches.

## Input format

UTF-8 text, one command per line; empty lines are ignored.

- `sym <name> <type> <value>`: defines (or redefines) a symbol. `<type>` is `unknown`, `bool`, `tristate`,
  `string`, `int` or `hex`. `<value>` is the rest of the line; it may be empty and may contain or start with spaces.
- `eval <tokens>`: evaluates an expression written in prefix notation, tokens separated by single
  spaces: `& a b`, `| a b`, `! a`, and the comparisons `= a b`, `!= a b`, `< a b`, `<= a b`, `> a b`, `>= a b`.
  Operands of `&`, `|` and `!` are expressions; operands of a comparison are symbol names.

## Output format

One line per `eval`: the value, a space, and the reads separated by spaces, `<name>.t` for `tri_value`
and `<name>.s` for `str_value`. An input without `eval` gives an empty output.

## Input domain

- At most 200,000 bytes. Names match `[A-Za-z0-9_]{1,40}`. An expression uses only names defined above it.
- A value has at most 2,000 characters from tab, printable ASCII and `→漢！😀`. Text is compared by code point.
- A `bool` value is `n` or `y`; a `tristate` value is `n`, `m` or `y`.
- No value is a number of magnitude 2^62 or more in the base its type is read in, so numbers and their difference fit in 64 bits.
- Expressions nest at most 1,000 levels deep.

`domain.py` is the exact definition.

## What is left out

Parsing of expressions and calculation of symbol values, which the larger `kconfiglib-` components cover.
