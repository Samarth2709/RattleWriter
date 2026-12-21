# jimtcl-s2-glob

UTF-8 glob-style pattern matching (`JimGlobMatch`), character-set matching (`JimCharsetMatch` in both
glob and `scan` modes), and the UTF-8 decoding and upper-case folding helpers (`utf8_tounicode`,
`utf8_upper`) from [Jim Tcl](https://github.com/msteveb/jimtcl) at commit `6c4d329`.

## Code under test

- `src/glob.c`, lines 8–191: `utf8_tounicode_case()`, `JimCharsetMatch()`, and `JimGlobMatch()`,
  excerpted verbatim from `jim.c`. Lines 1–6 are includes and `#define JIM_NOCASE 1` from `jim.h`.
- `src/utf8.c`, lines 110–148 (`utf8_tounicode`) and 166–191 (`cmp_casemap`, `utf8_map_case`,
  `utf8_upper`): whole upstream `utf8.c` is included, with the other UTF-8 helpers (`utf8_fromunicode`,
  `utf8_charlen`, `utf8_strlen`, `utf8_index`, `utf8_prev_len`, `utf8_lower`, `utf8_title`) left out of
  scope because glob/charset matching does not call them.
- `src/utf8.h`: verbatim from upstream.
- `src/jim-config.h`: minimal shim enabling `JIM_UTF8` and `USE_UTF8`.
- `src/_unicode_mapping.c`: case-mapping lookup table generated from upstream `UnicodeData.txt` via
  `tclsh parse-unidata.tcl UnicodeData.txt` (out of scope as generated data).

## Input

Zero or more lines, each ending with `\n`. Fields are separated by single spaces. Byte strings are
encoded in lower-case hex (two digits per byte), with `-` denoting the empty byte string.

- `g <nocase> <pattern-hex> <string-hex>`
  - `nocase`: `0` (case-sensitive) or `1` (`JIM_NOCASE`).
  - Calls `JimGlobMatch(pattern, plen, string, slen, nocase)`.
- `c <flags> <codepoint> <pattern-hex>`
  - `flags`: bitmask `0..3` (`1` = `JIM_NOCASE`, `2` = `JIM_CHARSET_SCAN`).
  - `codepoint`: decimal integer in `0..2097151` (`0..0x1fffff`).
  - Calls `JimCharsetMatch(pattern, plen, codepoint, flags)`.

## Output

One line per input line:
- For `g`: `1` if the pattern matches the string, `0` otherwise.
- For `c`: `-1` if `JimCharsetMatch` returns `NULL`, otherwise the decimal byte offset `p - pattern`
  where matching stopped (pointing at the closing `]` or at the end of `pattern` if `]` is missing).

## Domain

- Total input size at most 2,000,000 bytes.
- Every line matches one of the two formats above, with `codepoint` in `0..0x1fffff` (no leading
  zeros except `0`).
- Backtracking bound on `g`: a pattern has at most 20 maximal contiguous `*` runs, and
  `comb(slen + runs, runs) * max(1, plen_eff) <= 5,000,000` (where `plen_eff` is `plen` after
  collapsing adjacent `*` runs), with total work across all lines at most `20,000,000`.
- Empty-string safety rule on `g`: upstream `JimGlobMatch` decrements `slen` below zero when
  matching an empty string against a pattern that consumes a character and continues; therefore when
  `string` is empty (`-`), `pattern` may not contain a NUL byte (`0x00`) and may not start with `?`
  if `plen > 1`.
- Both valid and invalid UTF-8 byte sequences are in the domain (invalid sequences decode byte-by-byte
  as code points `0x80..0xff`). Case folding uses ASCII `isascii`/`toupper` in the `"C"` locale plus
  the BMP table in `_unicode_mapping.c` (code points `> 0xffff` are unchanged).
- [domain.py](domain.py) is the exact definition.
