# html5lib-s1-numeric-entity

`HTMLTokenizer.consumeNumberEntity` from [html5lib-python](https://github.com/html5lib/html5lib-python)
at commit `fd4f032`. It reads the digits of a numeric character reference (`&#128;`, `&#x1F600;`) and
returns the character they stand for, with the parse errors HTML defines for bad references.

## Code under test

`src/html5lib/_tokenizer.py`: the method `consumeNumberEntity`, without its docstring and comments and
without the `except ValueError` branch (lines 70–72), which only runs on Python builds with 16-bit
characters. The method reads two tables in `src/html5lib/constants.py`.

Both files are excerpts of the upstream files of the same name. The upstream module also has
`from six import unichr as chr`, which on Python 3 is the built-in `chr`; the excerpt leaves it out.
The character stream (`char`, `unget`) is a few lines in `runner.py`.

## Input

UTF-8 text. Each non-empty line is one call on a new tokenizer:

| Line | Call |
|---|---|
| `d <text>` | `consumeNumberEntity(False)` with the stream at the start of `<text>` |
| `x <text>` | `consumeNumberEntity(True)` with the stream at the start of `<text>` |

`<text>` is what follows `&#` or `&#x` in a document. It starts with at least one digit of that base
(`0-9`, or `0-9A-Fa-f` for `x`) and goes on with any characters; the stream ends at the end of the line.
Lines end with LF. The last LF is optional.

## Output

One line per call, fields separated by single spaces:

1. The returned string, as code points in lower-case hexadecimal separated by commas.
2. The tokens the call queued, in order: the token type (always 7, a parse error), `:`, the error code
   and, when the error carries the number, `:` and the number in decimal
   (`7:illegal-codepoint-for-numeric-entity:55296`).
3. `rest=` and the code points still unread in the stream, in the same form as field 1. Left out when
   nothing is left.

Example: `d 128x` gives `20ac 7:illegal-codepoint-for-numeric-entity:128 7:numeric-entity-without-semicolon rest=78`.

## Domain

Input in the format above, valid UTF-8, at most 1,000,000 bytes. A reference has at most 4,000 digits,
leading zeros included, and its value fits in signed 64 bits. [domain.py](domain.py) is the exact
definition; anything it rejects is never tested.
