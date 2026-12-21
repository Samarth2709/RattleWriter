# kconfiglib-s2-macro

## What it does

The preprocessor of Kconfiglib (`kconfiglib.py`, commit `b8535af53f0650a69e52db4bf8585c09d55852e7`): variable
assignments (`=` recursive, `:=` immediate, `+=` append), macro calls `$(name,arg,...)` with nested calls and
nested parentheses, numbered arguments, recursion detection, built-in and user-defined functions, environment
variables, and the expansion of macros inside quoted strings and symbol names.

`src/preprocessor.py` is an excerpt: the preprocessor methods of `Kconfig`, the class `Variable`, the built-in functions
and the regular expressions they use. The runner supplies the state that `Kconfig.__init__()` would set up.

## Input format

UTF-8 text, one command per line. Everything after the command and one space is taken literally. Empty lines are ignored.

| Command | Effect | Output |
|---|---|---|
| `let <text>` | moves to the next line of the file, then `_parse_assignment(text)` | `ok` |
| `str <text>` | `_expand_str(text, 0)`; the text starts with a quote | the text up to the end of the string, and the rest |
| `name <before>@<text>` | `_expand_name()` on `before` + `text`, starting at `text` | the name, the text up to the next token, the rest |
| `whole <text>` | `_expand_whole(text, ())` | the result |
| `call <name>,<arg>,...` | `expanded_value_w_args(arg, ...)` of a variable | the result, or `undefined` |
| `value <name>` | `expanded_value` of a variable | the result, or `undefined` |
| `dump` | | `vars <count>`, `repr()` and `_n_expansions` of each variable in order of creation, `env` and the sorted `env_vars` |
| `env <name> <value>` | sets an environment variable (there are none at the start) | none |
| `at <file> <line>` | sets the current location (at the start `Kconfig` line 0) | `ok` |
| `newline on`, `newline off` | whether `let`, `str` and `name` add a line feed to the text (at the start they do) | none |
| `reset` | forgets everything, including environment variables | `reset` |

Built-in functions are `info`, `warning-if`, `error-if`, `filename` and `lineno`. The user-defined ones
(`FUNCTIONS` in `runner.py`, with the least and greatest number of arguments) are `args`, `one`, `one-or-more`,
`opt` and `location`.

## Output format

Results that are text are printed in quotes, with `\` as `\\` and a line feed as `\n`. Before the result of a command come the
messages of `$(info,...)`, as `info: <message>`, and then the warnings, as Kconfiglib words them.

A `KconfigError` prints `error: KconfigError <file>:<line>` with the current location. After an error, commands
are skipped until the next `reset`, because Kconfiglib does not continue after one.

The runner limits the work of a script, because macros can grow without bound. It prints `error: Limit` and behaves as after
an error when, since the last `reset`, a call of `_fn_val()` is the 5,001st, is nested 401 deep, or has arguments
(with the name) of more than 10,000 characters in total; when the called variable has a value of more than 10,000 characters,
or the length of the value times the length of the arguments is over 4,000,000; and when the result is
longer than 10,000 characters or all results together exceed 1,000,000. The check is `Kconfig._fn_val()` in `runner.py`.

A variable that is used inside the `:=` assignment that creates it has no value yet. Kconfiglib fails there with an `AttributeError`; the
runner prints `error: NoValue`, which acts as an error.

## Input domain

- At most 200,000 bytes; at most 1,000 `$(` in a line.
- Text holds tab, printable ASCII and `→漢！😀`. Names of environment variables match `[A-Za-z0-9_.-]{1,60}`.
- Any text is allowed in a command, including malformed macro calls.

`domain.py` is the exact definition.

Python's `int()` decides whether a macro is a numbered argument, so `$(-1)`, `$( 1 )` and `$(+1)` are arguments. A negative
number counts from the end and `$(0)` is the name of the function.

## What is left out

`$(shell,...)` (no processes), the tokenizer and everything after it.
