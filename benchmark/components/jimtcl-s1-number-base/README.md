# jimtcl-s1-number-base

`JimNumberBase()` from [Jim Tcl](https://github.com/msteveb/jimtcl) at commit `6c4d329`. Jim's integer
parser calls it first: it looks at the front of a number string, finds the sign, and recognises the
base prefixes `0x`, `0o`, `0b` and `0d`.

## Code under test

`src/number_base.c`, lines 7–55: the function, copied from `jim.c`. Lines 1–5 are an include and a
macro from `jim.h`. Nothing is left out.

## Input

Zero or more lines. Each line, including the last, ends with `\n` and holds one string in lower-case
hex, two digits per byte. An empty line is the empty string.

## Output

One line per input line, with three decimal integers separated by single spaces:

```
<return value> <*base> <*sign>
```

The string is passed as a C string, so it ends at its first zero byte or at the end of the line.

## Domain

Input in the format above, at most 4,000,000 bytes. Strings may contain any byte, may be malformed as
numbers, and may be as long as the size limit allows. "Space" is C's `isspace` in the "C" locale: the
six bytes 0x09 to 0x0d and 0x20. [domain.py](domain.py) is the exact definition.
