# tlsf-s2-bins

The segregated free-list bin engine from [tlsf-bsd](https://github.com/sysprog21/tlsf-bsd) at commit `89d0631`:
size adjustment (`align_up`, `adjust_size`), bin rounding (`block_size_mask`, `round_block_size`,
`floor_block_size`), size-class mapping (`log2floor`, `mapping`), two-level bitmap search (`bitmap_ffs`,
`block_find_suitable`), doubly-linked free-list maintenance (`block_size`, `block_set_size`, `bin_set_head`,
`free_list_link`, `free_list_unlink`, `insert_free_block`, `remove_free_block`, `block_insert`, `block_remove`),
and `bins_reset()`.

## Code under test

- `src/tlsf.h` is a verbatim copy of upstream `include/tlsf.h`.
- `src/bins.c` is an excerpt of upstream `src/tlsf.c` pinned to the default 64-bit configuration
  (`TLSF_MAX_POOL_BITS=39`, `ALIGN_SIZE=8`, `BLOCK_SIZE_MIN=24`, `TLSF_MAX_SIZE=2^38-8`, 32×32 bins), using
  portable `bitmap_ffs()` and `log2floor()`. Upstream `/*@ ... */` Frama-C contracts are kept intact.
  `ASSERT` is compiled out.
- Left out: physical pool memory, block splitting/coalescing, `tlsf_malloc`/`free`/`realloc`/`aalloc`,
  `tlsf_resize`, `tlsf_check`, and `tlsf_get_stats` (tested in S3 and S4 components).

## Input

Line-oriented script (empty lines skipped; final newline optional). All integers are canonical unsigned 64-bit
decimals (`0` or `[1-9][0-9]*`), separated by single spaces. The runner owns 4,096 block nodes (`0..4095`)
and initializes the allocator with `bins_reset()`.

- `reset` — calls `bins_reset(&state)` and marks all nodes not-live.
- `ins <id> <size> <flags>` — if node `<id>` is currently in a bin, removes it first; sets `header = flags`
  (`0..3`), applies `block_set_size(&nodes[id], size)` (`size` multiple of 8 in `24..2^39-8`), and calls
  `block_insert(&state, &nodes[id])`.
- `rem <id>` — if node `<id>` is live, calls `block_remove(&state, &nodes[id])`; otherwise prints `empty`.
- `take <size>` — runs the full lookup pipeline for any `size` in `0..2^64-1`: `adjust_size(size, 8)`, checks
  `> TLSF_MAX_SIZE`, otherwise calls `round_block_size`, `mapping`, `block_find_suitable`, and if found,
  `remove_free_block`.
- `adj <size> <align>` — calls `adjust_size(size, align)` (`size` in `0..2^64-1`, `align` a power of two in
  `1..2^38`).
- `rnd <size>` — calls `round_block_size(size)`, `floor_block_size(size)`, and `mapping(size)` (`size` multiple
  of 8 in `8..TLSF_MAX_SIZE`).
- `flr <size>` — calls `floor_block_size(size)` (`1 <= size < 2^39`, including values above `TLSF_MAX_SIZE` and
  unaligned values).
- `dump` — prints the first-level bitmap `fl`, all non-zero second-level bitmaps `sl`, and every non-empty bin's
  doubly-linked list in order with `prev_free` back-link verification.

## Output

- `reset` -> `reset`
- `ins` -> `ins <id> <block_size> <flags>`
- `rem` -> `rem <id> ok` or `rem <id> empty`
- `take` -> `take oversize <adj>`, `take none <adj> <rnd> <fl> <sl>`, or `take <id> <adj> <rnd> <fl> <sl> <bsize>`
- `adj` -> `adj <result>`
- `rnd` -> `rnd <round> <floor> <fl> <sl>`
- `flr` -> `flr <result>`
- `dump` -> `dump fl <fl>`, then `sl <i> <mask>` lines, then `bin <i> <j> <id>:<size>:<flags>:<prev_ok> ...` lines.

## Domain

- 64-bit unsigned `size_t` with `TLSF_MAX_POOL_BITS=39` (`TLSF_MAX_SIZE = 274877906936 = 2^38 - 8`).
- Input size at most 100,000 bytes; at most 500 `dump` lines and `(ins_count + 1) * dump_count <= 200,000`.
- Re-inserting a live node removes it first, and removing a non-live node is a no-op, so every in-domain script
  is free-list-valid by construction.
- [domain.py](domain.py) is the exact definition.
