# html5lib-s2-entities

`HTMLTokenizer.consumeEntity`, `consumeNumberEntity`, `processEntityInAttribute`, and the prefix-lookup
methods of `html5lib._trie.Trie` from [html5lib-python](https://github.com/html5lib/html5lib-python) at
commit `fd4f032`. Together they decode HTML5 named and numeric character references in data/RCDATA and
attribute contexts, reporting parse errors and leaving unread characters in the stream.

## Code under test

- `src/html5lib/_tokenizer.py`: excerpt containing `consumeNumberEntity` (without the UCS-2 narrow-build
  fallback on lines 79–81), `consumeEntity`, and `processEntityInAttribute`.
- `src/html5lib/_trie/_base.py`: `Trie.longest_prefix`.
- `src/html5lib/_trie/py.py`: `Trie.__contains__` and `Trie.has_keys_with_prefix`.
- `src/html5lib/constants.py`: excerpt with the entity lookup table, replacement table, character sets,
  and token types used by the methods above (data, not in mutation/coverage scope).
- `deps/six.py`: vendored `six` 1.17.0 (MIT, `deps/LICENSE.six`).

The unused `Trie` methods (`keys`, `__len__`, `__iter__`, `__getitem__`, `longest_prefix_item`) and the
Python 2 `ImportError` fallback in `_trie/_base.py` are out of scope because `consumeEntity` never calls
them. The minimal character stream (`char`, `unget`) lives in `runner.py`.

## Input

UTF-8 text. Each non-empty line is one call on a fresh `HTMLTokenizer`:

| Line | Call |
|---|---|
| `d <text>` | `consumeEntity()` (data or RCDATA state) |
| `q <text>` | `processEntityInAttribute('"')` (double-quoted attribute value) |
| `s <text>` | `processEntityInAttribute("'")` (single-quoted attribute value) |
| `u <text>` | `processEntityInAttribute(">")` (unquoted attribute value) |

`<text>` is what follows `&` in a document (it may be empty to test `&` at EOF). Lines end with LF; the
final LF is optional. Six backslash escapes are decoded in `<text>` so control characters and newlines can
appear inside a line: `\\`, `\n`, `\r`, `\t`, `\f`, `\0`. Any other backslash sequence is out of domain.

For attribute calls (`q`, `s`, `u`), `currentToken` starts as `{"data": [["a", "x"], ["b", "y"], ["c", "z"]]}`,
so `processEntityInAttribute` appends its decoded text to the last attribute's value (`"z"`).

## Output

One ASCII line per non-empty input line, fields separated by single spaces:

1. For `q`, `s`, `u`: `attr=` followed by the code points of `currentToken["data"][2][1]` in lower-case
   hexadecimal separated by commas.
2. Each queued token in order:
   - Parse error (type 7): `7:<error-code>` or `7:<error-code>:<charAsInt>` when `datavars` is present.
   - Characters (type 1) or SpaceCharacters (type 2): `<type>:<hex-code-points>`.
3. `rest=<hex-code-points>` for the characters still unread in the stream (omitted if empty).

Example: `d notit` produces `7:named-entity-without-semicolon 1:ac,69 rest=74`.
Example: `q notit` produces `attr=7a,26,6e,6f,74,69 7:named-entity-without-semicolon rest=74`.

## Domain

Valid UTF-8 of at most 1,000,000 bytes matching the line format above. If the decoded `<text>` begins a
numeric reference (`#` followed by decimal digits, or `#x`/`#X` followed by hex digits), those digits
number at most 4,000 (leading zeros included) and their integer value fits in signed 64 bits (`< 2^63`).
[domain.py](domain.py) is the exact definition; anything it rejects is never tested.
