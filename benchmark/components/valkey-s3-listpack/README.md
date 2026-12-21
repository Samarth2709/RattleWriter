# valkey-s3-listpack

The listpack of [Valkey](https://github.com/valkey-io/valkey) at commit `6a3f40e`: a list of strings and integers packed into one block of
memory, which small hashes, sets, sorted sets and the nodes of long lists are made of.

## Code under test

`src/listpack.c`, the whole file, unchanged. Not in scope: `lpRepr`, which prints addresses, `lpFreeVoid`, and a block under `#if 0`.

A listpack is 4 bytes total size, 2 bytes number of entries (65535 = not known), the entries, and `ff`. An entry is an encoding byte, sometimes
length bytes, the data, and the entry's length written backwards. Metadata entries (`f5`) hang on the entry before them and are not counted.

Not under test: `src/util.c` (an excerpt: integers to and from strings), `src/zmalloc.h`, `src/shim.c` and `src/config.h`, which stand in for the
server's allocator, assertion handler and platform macros. An allocation is always as large as asked for.

## Input and output

One command per line. Integers are decimal. A byte string `<s>` is `-` (empty) or hex parts joined by `+`, each with an
optional repeat count: `6162*3+00` stands for the bytes of `ababab` and a zero byte. Byte strings are printed in hex, `-` if empty. More than
256 bytes are printed as `#<length>:<checksum>`; the checksum starts at 0 and becomes `(h * 257 + byte + 1) mod 4294967291` for
each byte.

`srand <x>` sets what the library's calls of `rand()` return: x first, and after each call x becomes
`x * 48271 mod 2147483647`. At the start x is 1. `RAND_MAX` is 2147483647.

Four listpacks, 0 to 3, all empty at the start; `lp use <k>` picks the one the other commands work on. Each has a cursor, at first on
nothing. Entries are printed as `s:<bytes>` or, if stored as an integer, `i:<n>:<the digits as bytes>`.

| Command | Meaning |
|---|---|
| `lp use <k>` | no output |
| `lp new <capacity>` | start again with an empty listpack |
| `lp append <s> <times>`, `lp prepend <s> <times>` | add the string that many times |
| `lp appendint <n> <times>`, `lp prependint <n> <times>` | add n, n+1, n+2, ... |
| `lp deleterange <index> <n>` | `lpDeleteRange` |
| `lp deletebatch <first> <step> <n>` | `lpBatchDelete` of the entries at first, first+step, ...: at most n, stopping at an index that is out of range or on the other side of 0 |
| `lp merge <i> <j>` | `lpMerge`; prints `in <k>`, the slot that holds the result, which becomes the current one. `no` if i = j |
| `lp copy <k>` | `lpDup` of listpack k into the current one |
| `lp load <m> <s>` | `lpValidateIntegrity(s, length, NULL, NULL, m)`; if it returns 1, s becomes the current listpack. Prints the result |
| `lp insert <where> <s>`, `lp insertint <where> <n>`, `lp insertmeta <where> <n>` | insert `before` or `after` the cursor or `replace` its entry, by a string, an integer, a metadata integer. The cursor goes where the library says |
| `lp delete`, `lp deletefrom <n>` | delete the entry at the cursor, or n entries from there on |

All of these except `use` print the cursor, ` = ` and the whole listpack as bytes. The cursor is printed as `nil`, or `@<offset> ` followed by the
entry, `meta:<n>` or `end` (the end marker). A change of the listpack that is not made at the cursor sets it to nil. `no` means that there was nothing to
do it to: no entry at the cursor, `after` or `replace` at the end marker, metadata in place of a normal entry or the reverse,
`deletefrom` on metadata.

| Command | Meaning |
|---|---|
| `lp first`, `lp last`, `lp next`, `lp prev`, `lp seek <index>` | move the cursor with the function of that name |
| `lp start` | `lpStart`: the first entry even if it is metadata, or the end marker |
| `lp meta` | move the cursor to the metadata of its entry, `lpGetMetadata` |
| `lp find <s> <skip>` | `lpFind` from the cursor |
| `lp compare <s>` | `lpCompare` with the entry at the cursor |
| `lp info` | `lpLength` and `lpBytes` |
| `lp dump` | every entry from first to last, metadata in brackets, then the offsets from last to first |
| `lp check <m> <k> <s>` | `lpValidateIntegrity` on s; for k >= 0 with a callback that prints the entry's first byte and the count it is given and accepts k entries |
| `lp scan <s>` | `lpValidateFirst`, then `lpValidateNext` until it fails or ends: results and offsets, -1 for null |
| `lp decode <s>` | `lpGet` on one entry, valid or not, followed by zeros: `s:<offset>:<length>` or `i:<n>` |
| `lp estimate <n> <times>`, `lp safe <n>` | `lpEstimateBytesRepeatedInteger`; `lpSafeToAdd` with the listpack and with null |
| `lp randompair <n> <v>`, `lp randomentries <n> <v>`, `lp randompairs <n> <v>`, `lp randomunique <n> <v>` | the random pickers, for n results, with values too if v = 1; `no` if there is not one entry (`randomentries`) or pair (the others) |
| `lp randomnext <n> <even>` | pick n entries with `lpNextRandom` the way its comment shows |

For example

    lp append 6869 1
    lp prependint 300 1
    lp first
    lp insert after 35
    lp dump

prints

    nil = 0b000000010082686903ff
    nil = 0e0000000200c12c0282686903ff
    @6 i:300:333030
    @9 i:5:35 = 100000000300c12c02050182686903ff
    i:300:333030 i:5:35 s:6869 | 11 9 6

## Domain

Complete lines as above with the limits on numbers that [domain.py](domain.py) sets, at most 1,000,000 bytes of them, adding at most 40,000,000 bytes of data and
asking for at most 300,000,000 bytes of work by the simple upper bounds in `domain.py`. Anything it rejects is never tested. Listpacks near
1 GB and entries of 2^28 bytes cannot be reached.
