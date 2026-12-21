# libyaml-s1-check-utf8

`yaml_check_utf8` from [libyaml](https://github.com/yaml/libyaml) at commit `1ebd83d` (release 0.2.7).
libyaml calls it on every anchor, tag and scalar value that an application passes to its API. It
returns 1 when the bytes are well-formed UTF-8 by libyaml's rules and 0 when they are not. The source
decides what those rules are; they are not exactly the rules of the Unicode standard.

## Code under test

`src/check_utf8.c`, function `yaml_check_utf8`: an unchanged excerpt of upstream's `src/api.c`. The
include and the typedef above it are the only lines added.

## Input

One request per line. Empty lines are ignored. `<hex>` is the byte string as pairs of lower-case hex
digits, or `-` for the empty string. Any byte value may appear, including 00.

| Line | Output line |
|---|---|
| `check <hex>` | `1` or `0`: the function's result for the whole string |
| `prefixes <hex>` | n + 1 digits for a string of n bytes: the result for its first 0 bytes, first 1 byte, ..., all n bytes |

Example: `prefixes 41c3a9` prints `1101`.

## Output

One line per request, in order.

## Domain

Requests in the format above, at most 1,000,000 bytes in total. The string of a `prefixes` line has at
most 2,000 bytes, and the squares of the lengths of all `prefixes` strings add up to at most 50,000,000
(this only bounds the running time). [domain.py](domain.py) is the exact definition; anything it
rejects is never tested.

## Left out

The rest of `src/api.c`, including the functions that call `yaml_check_utf8`.
