# tlsf-s1-search

`bitmap_ffs()` and `block_find_suitable()` from [tlsf-bsd](https://github.com/sysprog21/tlsf-bsd) at commit
`89d0631`. The allocator maintains a 32-bit first-level bitmap `fl` and 32 second-level 32-bit bitmaps `sl[i]`.
Given a target bin `(fl, sl)`, `block_find_suitable()` locates the smallest non-empty bin at or above `(fl, sl)`
in O(1) time using `bitmap_ffs()` (find first set bit) and returns the head pointer of that bin.

## Code under test

- `src/tlsf.h` is a verbatim copy of upstream `include/tlsf.h` (used for the `tlsf_t` and `tlsf_block` types).
- `src/search.c` is an excerpt of upstream `src/tlsf.c` containing portable `bitmap_ffs()` (the
  `TLSF_NO_INTRINSICS` path) and `block_find_suitable()`, pinned to the default 64-bit configuration
  (`TLSF_MAX_POOL_BITS=39`, 32 first-level classes × 32 second-level classes). Upstream's `/*@ ... */` Frama-C
  annotations are preserved verbatim. `ASSERT` is compiled out as in a normal upstream build.

## Input

A line-oriented script (empty lines are skipped; the last line may omit its trailing newline). All integers are
canonical unsigned decimals (`0` or `[1-9][0-9]*`), separated by single spaces:

- `set <fl> <mask>` — sets `sl[fl] = mask` (`0 <= fl <= 31`, `0 <= mask <= 4294967295`) and keeps bit `fl` of
  the first-level bitmap `fl` coherent (`mask != 0`). Produces no output.
- `clear` — clears all bitmaps (`fl = 0`, `sl[0..31] = 0`). Produces no output.
- `find <fl> <sl>` — calls `block_find_suitable(&state, &fl, &sl)` (`0 <= fl <= 31`, `0 <= sl <= 31`).
- `ffs <x>` — calls `bitmap_ffs(x)` (`1 <= x <= 4294967295`).

Each `state.block[i][j]` is pre-populated with a distinct slot `(i, j)` so the runner can report which bin slot
pointer `block_find_suitable()` actually returned.

## Output

- For `find`:
  - `none <fl> <sl>` when `block_find_suitable()` returns `NULL` (printing the final values of `fl` and `sl`).
  - `found <fl> <sl> <bi> <bj>` when it returns a non-null pointer, where `(fl, sl)` are the updated out-parameters
    and `(bi, bj)` identify the slot pointer returned.
- For `ffs`:
  - `ffs <index>` where `<index>` is in `0..31`.

```
set 2 20
find 2 0
find 2 3
find 2 5
ffs 20
```

gives

```
found 2 2 2 2
found 2 4 2 4
none 2 5
ffs 2
```

## Domain

- 64-bit build with `TLSF_MAX_POOL_BITS=39` (`FL_COUNT = 32`, `SL_COUNT = 32`).
- Input size at most 100,000 bytes.
- Only the four commands above, with canonical unsigned decimal operands in range.
- Because `set` keeps `state.fl` coherent with `state.sl`, `block_find_suitable()` never violates its
  coherence precondition (`(t->fl & (1U << i)) != 0` iff `t->sl[i] != 0`) and `bitmap_ffs()` is never called
  with `0`.
- [domain.py](domain.py) is the exact definition.
