# jimtcl-s4-regexp

Jim Tcl's built-in UTF-8 regular expression engine (`jim_regcomp`, `jim_regexec`, `jim_regerror`,
`jim_regfree`) from [Jim Tcl](https://github.com/msteveb/jimtcl) at commit `6c4d329`.

## Code under test

- `src/jimregexp.c`, lines 57–1775 and 1929–1972: whole upstream file, excluding only the `#if defined(DEBUG)`
  debug-dump routines (lines 1776–1928) which are not compiled.
- `src/utf8.c`, lines 46–61 (`utf8_charlen`), 80–87 (`utf8_index`), 110–148 (`utf8_tounicode`), and
  166–191 (`cmp_casemap`, `utf8_map_case`, `utf8_upper`): whole upstream `utf8.c` is included, with
  unused helpers (`utf8_fromunicode`, `utf8_strlen`, `utf8_prev_len`, `utf8_lower`, `utf8_title`) left
  out of scope.
- `src/jimregexp.h`, `src/utf8.h`: verbatim from upstream.
- `src/jim-config.h`, `src/jimautoconf.h`, `src/jim.h`: minimal pinned shims enabling `JIM_REGEXP` and
  `JIM_UTF8`/`USE_UTF8` and defining `UCHAR(c)`.
- `src/_unicode_mapping.c`: generated from upstream `UnicodeData.txt` via `parse-unidata.tcl` (out of scope).

## Input

Zero or more newline-terminated lines, fields separated by single spaces. Strings are valid UTF-8
(no NUL bytes) encoded in lower-case hex, with `-` for the empty string.

- `m <cflags> <eflags> <nmatch> <pat-hex> <str-hex>`:
  - Compiles `<pat>` with `cflags` (`REG_ICASE=2`, `REG_NEWLINE_ANCHOR=4`, `REG_NEWLINE_STOP=8`,
    `REG_EXPANDED=32`).
  - On compile error: prints `comp <rc> <errstr>`.
  - Otherwise runs `jim_regexec` with `nmatch` (`1..101`) and `eflags` (`0` or `REG_NOTBOL=16`), and
    prints `exec <rc> <re_nsub>` followed by ` <so>:<eo>` for each `0 <= i < nmatch` when `rc == 0`.
- `a <cflags> <eflags> <pat-hex> <str-hex>`:
  - Compiles `<pat>` once and finds up to 1,000 non-overlapping matches using repeated `jim_regexec`
    calls (setting `REG_NOTBOL` after the first match), printing `all <re_nsub>` followed by
    ` [<so0>:<eo0>,...]` for each match (up to 16 capture groups per match).
- `e <errcode> <bufsize>`:
  - Calls `jim_regerror(errcode, NULL, buf, bufsize)` (`bufsize` in `0..128`) and prints
    `err <return-value> <buf>`.

## Domain

- Total input size at most 1,000,000 bytes; sum of `max(1, len(pat) + len(str))` across lines at most 500,000.
- Patterns and strings are valid UTF-8 without embedded NUL bytes (`0x00`), since `jim_regcomp`/`jim_regexec`
  take NUL-terminated C strings and `utf8_index` assumes valid UTF-8.
- After REG_EXPANDED has been applied, a pattern has no `\` directly before a non-ASCII character (the original reads one
  byte of it as a `char`, whose sign differs between machines) and no `\U` with 8 hex digits of `80000000` or more.
- In `{min<separator>max}` the original takes any one character as the separator, and allows white space and a `+`
  before `max`. All of that is in the domain. Counts have at most 9 digits and `max` has no minus sign, because
  `strtoul` would wrap.
- A pattern has at most 20,000 characters, 250 nested parentheses, 2,000 `|` and 1,000 items other than plain
  characters. A string has at most 200,000 characters.
- The matcher is a recursive backtracking one, so its work is bounded. Counted over all start positions and all ways
  through the pattern it visits at most 1,000,000 places, gives back at most 100,000,000 characters from simple
  repeats, and goes round a repeated group at most 1,000 times.
- Excluded: a group repeated 100 times or more whose body can match nothing. The original goes round it without moving
  until the stack is used up. Note that it keeps the count of an inner repeated group while the outer group goes round,
  so an inner repeated group counts as one that can match nothing, whatever its minimum: `((ab)+)*` is excluded,
  `((ab)+x)*` is not.
- [domain.py](domain.py) is the exact definition.
