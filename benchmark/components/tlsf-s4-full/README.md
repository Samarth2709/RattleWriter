# tlsf-s4-full

The complete [tlsf-bsd](https://github.com/sysprog21/tlsf-bsd) allocator core at commit `89d0631`: a two-level
segregated-fit allocator with fixed and dynamic pools, malloc, calloc, aligned allocation, realloc, free, pool append and
reset, statistics, and a heap checker.

## Code under test

`src/tlsf.c` and `src/tlsf.h` are byte-for-byte upstream `src/tlsf.c` and `include/tlsf.h`, with all proof annotations
(ACSL comments). The build is 64-bit little-endian with three pinned macros:

- `TLSF_MAX_POOL_BITS=20`: a dynamic arena of at most 1 MiB, `TLSF_MAX_SIZE` = 524,280, fixed pools of at most 524,304
  bytes at init, 13 x 32 bins. Every limit can be reached inside the runner's buffer.
- `TLSF_ENABLE_CHECK`: compiles `tlsf_check()`.
- `TLSF_NO_INTRINSICS`: the portable bit scans, the same code on every platform.

`tlsf.c` has 1,106 lines that are neither blank nor comment, and all of them are part of the library to translate. The
measured scope (coverage, planted bugs) is 877 of them plus 29 lines of `tlsf.h`. The other 229 cannot change an output
of this build: includes, static and run-time assertions, code for other compilers and word sizes, the weak default
`tlsf_resize()` (the runner supplies its own), the sanitizer and fill-pattern macros with `block_poison_free()`, and two
helpers used only by assertions (`block_can_split()`, `check_sentinel()`).

Not included: the thread wrapper `tlsf_thread.c` and the C++ headers.

## The runner

`runner.c` owns a buffer of 1 MiB + 64 KiB whose start, `base`, is aligned to 2^19 bytes, so every offset is the same on
every host, and 2,048 slots (`0..2047`) that hold a live pointer or nothing. Addresses are printed as offsets from `base`,
`-1` for NULL. `tlsf_unit.c` compiles `src/tlsf.c` and sends the report of a failed `tlsf_check()` (upstream: a message
on stderr and `abort()`) to the runner, which prints `error: <Kind>` and goes on. The table of kinds, one for each check,
is `check_kinds` in `runner.c`.

## Input

One command per line, fields separated by single spaces, canonical unsigned decimals. Empty lines are skipped; the final
newline is optional. The allocator starts as an empty dynamic pool.

Pools:

- `dyn`: a new empty dynamic pool, empty slots, and a fresh backend (capacity 1048576, nothing refused).
- `init <off> <bytes>`: `tlsf_pool_init(base + off, bytes)`. Empties the slots only on success.
- `reset`: `tlsf_pool_reset`. Empties the slots when the pool is fixed.
- `append <off> <size>`: `tlsf_append_pool(base + off, size)`.
- `append_end <delta> <size>`: the same at `<delta>` bytes after the current end of the pool (`base + <delta>` without a
  pool). Prints `append_end skip`, without a call, when the region would leave the buffer.
- `append_sep <size>`: the same with memory outside the buffer.
- `setcap <bytes>`: the most the backend `tlsf_resize()` grants. `refuse <n>`: its next `<n>` nonzero calls fail.
  `refuse_shrink <0|1>`: it declines to shrink.

Allocations (a command that stores into a slot first frees what the slot holds, except `realloc`):

- `alloc <slot> <size>`, `calloc <slot> <count> <size>`, `aalloc <slot> <align> <size>`, `realloc <slot> <size>`,
  `free <slot>`, `usable <slot>`.

Observation:

- `stats`: `tlsf_get_stats`. `check`: `tlsf_check`. `edge_nulls`: the calls with NULL arguments and with a control block
  that has a size but no arena. Prints the return codes, then a line `edge_stats` with the six fields of a statistics
  structure that held 7 in every field: after the call without an allocator, and after the call without an arena.
- `verify`: checks the byte pattern in every live block; prints live blocks, damaged blocks and an FNV-1a checksum.
- `dump`: `tlsf_check`, then the control block, every block in address order, the bitmaps and every free list.

Damage, to test the checker:

- `poke_<what> ...` notes one change to the heap, at most 8 before a `probe`. `probe` numbers the blocks in address order
  from 0 (the final sentinel is the last one), applies the changes in order, runs `tlsf_check` once, prints how many
  changes were applied and then `ok` or `error: <Kind>`, and undoes everything. A change that does not fit the heap (no
  such block, a link of a block that is not free) is left out.
- `poke_null` passes NULL. `poke_arena <d>` clears the arena pointer (0) or moves it by 1..7 bytes. `poke_total <n>` sets
  the pool size. `poke_fl <mask>` and `poke_sl <class> <mask>` flip bitmap bits. `poke_head <class> <bin> <j>` points a
  bin at block j. `poke_free <i>` and `poke_pfree <i>` flip the two status bits of block i. `poke_size <i> <n>` sets its
  size, `poke_span <i> <j>` stretches it up to block j. `poke_prev <i> <j>`, `poke_next_free <i> <j>` and
  `poke_prev_free <i> <j>` set its three links. For heads and free-list links, j = 2048 means the empty-list sentinel.

## Output

- Each command prints one line that starts with its name (`edge_nulls` prints two); `poke_*` prints nothing. `dump` prints one line per block, bitmap
  and bin.
- `resize <size> ok|fail` appears whenever the allocator calls the backend.
- `alloc`, `calloc`, `aalloc`, `realloc`: slot, offset, usable size, then one flag: cleared (`calloc`), aligned (`aalloc`),
  contents kept (`realloc`). `null`, `new`, `freed` and `fail <contents intact>` are the other outcomes.
- `stats`: return code, total free, largest free, total used, blocks, free blocks, overhead.
- `dump`: `blk <offset> <size> <free> <previous free> <offset of the previous block or -1>`, `sent` for the final
  sentinel, `sl <class> <bitmap>`, `bin <class> <bin> <offset>:<size>:<back link right>...`.

## A quirk to keep

`tlsf_append_pool` accepts 16 bytes of new room although the smallest block is 24. After a used last block that makes a
free block of 16 bytes at the end of the pool. Its payload holds `next_free` and `prev_free`, and the second word is also
the `prev` field of the sentinel behind it, which is written last. So the block's back link reads as the block itself, and
`dump` shows `0` for "back link right". Nothing else reads it: the next growth, append or free next to it merges it away.
The heap checker does report it, as `BlockTooSmall`.

## Domain

- Input of at most 100,000 bytes and 5,000 commands; at most 500 each of `dump`, `check` and `probe`, and 100 `verify`.
- `init` and `append` regions lie inside the buffer. `append` sizes of 2^20 and more are allowed: upstream refuses them
  before it looks at the memory.
- Sizes, counts and alignments are any unsigned 64-bit value. A slot is never freed twice and no foreign pointer is passed.
- `poke_size` takes 0, 8, 16, or a multiple of 8 from 2^20 to below 2^62; at most one `poke_size` or `poke_span` per
  `probe`. So the checker never follows a pointer or size that leads outside the heap.
- Two upper estimates bound the work: bytes filled and checked, at most 2^25, and blocks printed by `dump`, at most 100,000.
- [domain.py](domain.py) is the exact definition.
