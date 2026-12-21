# kconfiglib-s3-expr

## What it does

The expression front end of Kconfiglib (`kconfiglib.py`, commit `b8535af53f0650a69e52db4bf8585c09d55852e7`):

- `_tokenize()`: one line of a Kconfig file to tokens, with keywords, symbols, constant symbols, quoted strings, unquoted
  strings (with a style warning), comments, old spellings of `help`, and macro expansion inside strings and names
- the preprocessor: variables, functions, built-in functions, environment variables
- `_parse_expr()` and the functions around it: recursive descent over `||`, `&&`, `!`, parentheses and six comparisons, the rewriting
  of `m` to `m && MODULES` in conditions, `depends on A if B`, the simplifying `_make_and()` and `_make_or()`
- `expr_str()`, `expr_value()`, `expr_items()`, `split_expr()`, `_expr_depends_on()`, `escape()`, `unescape()`

`src/kconfexpr.py` is an excerpt. The runner supplies the state that `Kconfig.__init__()` would set up and a small class `Symbol`
whose type and value the script sets (in Kconfiglib they are calculated).

## Input format

UTF-8 text, one command per line. Everything after the command and one space is taken literally. Empty lines are ignored.

| Command | Effect and output |
|---|---|
| `line <text>` | The next line of the Kconfig file, with a line feed added. Prints the tokens, then parses the rest of the line by its first token (below). |
| `bare <text>` | Tokenizes the text without a line feed and without moving to a new line. Prints the tokens. |
| `sym <name> <type> <value>` | Creates the symbol if needed and sets its type (`unknown`, `bool`, `tristate`, `string`, `int`, `hex`) and value. Prints `ok`. |
| `escape <text>` | Prints `escape(text)`, `unescape(text)` and `unescape(escape(text))`. |
| `env <name> <value>` | Sets an environment variable (there are none at the start). Prints nothing. |
| `at <file> <line>` | Sets the current location (at the start `Kconfig` line 0). Prints `ok`. |
| `parsing on`, `parsing off` | Sets `_parsing_kconfigs`: whether new symbols are registered. Prints `ok`. |
| `dump` | Prints the names of `syms` and `const_syms` in order of creation, `repr()` and `_n_expansions` of the variables, the sorted `env_vars`, and the running conjunction and disjunction. |
| `reset` | Forgets everything, including environment variables. Prints `reset`. |

`line` parses, after the first token: `depends on` (`_parse_depends()`; the result is also added to a running conjunction with `_make_and()`,
which starts as `y`, and to a running disjunction with `_make_or()`, which starts as `n`); `if` and `visible if`
(`_expect_expr_and_eol()`); `default` and `def_bool` (`_parse_expr(False)` and `_parse_cond()`); `select` and `imply`
(`_expect_nonconst_sym()`, `_parse_cond()`); `range` (two `_expect_sym()`, `_parse_cond()`); `menu`, `comment`, `mainmenu`, `source` and `choice`
(`_expect_str_and_eol()`). Lines with any other first token are only tokenized.

## Output format

- Text in quotes has `\` as `\\` and a line feed as `\n`.
- A token is printed as the name of its `_T_` constant, as `text:"..."` for a string, as `sym:"..."` or `const:"..."` for a symbol, or as `end` for the final `None`.
- An expression is printed as a line with its structure in prefix form and eight indented lines: `expr_str()`, `expr_str()` with a custom
  symbol printer, `expr_value()`, `expr_items()` sorted by name (a constant symbol after a plain one), those items for which `_expr_depends_on()` holds, and
  `split_expr()` on `AND` and on `OR`.
- Before the result of a command come messages of `$(info,...)` as `info: <message>`, then warnings as Kconfiglib words them.
- A `KconfigError` prints `error: KconfigError <file>:<line>`. After an error, commands are skipped until the next `reset`.

Two limits belong to the runner. `bounded_int()` replaces `int()` (Python's rules: white space around the number, a sign, single `_` between digits, the prefixes `0x`, `0o`, `0b` in their base and in base 0,
and no leading zeros in base 0 except for zero itself): text over 100 characters and numbers of magnitude 2^62 or more are not numbers,
so all arithmetic fits in 64 bits. `Kconfig._fn_val()` stops a script whose macros grow too much and prints
`error: Limit`, which acts as an error: at the 5,001st call since the last `reset`, at a nesting of 401 calls, for arguments of more than 10,000 characters in
total, for a variable whose value has more than 10,000 characters or whose length times that of the arguments exceeds 4,000,000,
for a result over 10,000 characters, and for results of more than 1,000,000 characters in total.

`$UNAME_RELEASE` in a string stands for `6.1.0-rattle`. `$NAME` and `${NAME}` in a string are replaced by the environment variable by Python's
`os.path.expandvars()`: names are `[A-Za-z0-9_]+`, or any text but `}` between braces; unset ones stay as they are; replaced text is not scanned again.

Built-in preprocessor functions are `info`, `warning-if`, `error-if`, `filename` and `lineno`. The user-defined ones (`FUNCTIONS` in `runner.py`, with
the least and greatest number of arguments) are `args`, `one`, `one-or-more`, `opt` and `location`.

A variable that is used inside the `:=` assignment that creates it has no value yet. Kconfiglib fails there with an `AttributeError`; the
runner prints `error: NoValue`, which acts as an error.

## Input domain

- At most 200,000 bytes; at most 500 `$` and 1,000 characters out of `()!&|` in a line.
- Text holds tab, printable ASCII and `→漢！😀`. Environment values and symbol values have at most 200 characters.
- The text of `line`, `bare` and `escape` is otherwise arbitrary. Errors are part of the domain.

`domain.py` is the exact definition.

## What is left out

`$(shell,...)`, files, blocks and properties (`kconfiglib-s4-parse`), and the calculation of symbol values (`kconfiglib-s5-full`).
