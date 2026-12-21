# valkey-s1-backlen

Two functions from `src/listpack.c` of [Valkey](https://github.com/valkey-io/valkey) at commit `6a3f40e`.
A listpack stores the length of each entry a second time after the entry, so that the list can be
walked backwards. The length is cut into groups of seven bits, most significant group first; every byte
but the first has its high bit set.

## Code under test

`src/backlen.c`, an excerpt:

- `lpEncodeBacklen(buf, l)` writes the field for length `l` into `buf` and returns its size, 1 to 5
  bytes. With a null `buf` it only returns the size.
- `lpBacklenBytes(l, backlen)` returns the size of a field that is already in memory. The lengths 16383,
  2097151 and 268435455 exist in two widths; the first byte of the field tells which one it is.

`l` is an unsigned 64-bit number and all of it is used. From 2^35 on the field has no room for the top
bits: the first byte keeps the low eight bits of `l >> 28`, as the C assignment does.

## Input and output

One command per line, one output line per command. Numbers are decimal.

| Line | Call | Output |
|---|---|---|
| `write <l>` | `lpEncodeBacklen(buf, l)`, where `buf` is 8 bytes, all `aa` before the call | the result, a space, and the 8 bytes of `buf` in hex |
| `size <l>` | `lpEncodeBacklen(NULL, l)` | the result |
| `read <l> <byte>` | `lpBacklenBytes(l, p)`, where `p` points at one byte with value `byte` | the result |

For example `write 300` prints `2 02acaaaaaaaaaaaa`, and `read 16383 127` prints `2`.

## Domain

Zero or more lines as above, each ended by a newline, at most 100,000 bytes in all. `l` is between 0 and
2^63-1 and `byte` between 0 and 255, both without a sign or leading zeros. [domain.py](domain.py) is the
exact definition; anything it rejects is never tested.
