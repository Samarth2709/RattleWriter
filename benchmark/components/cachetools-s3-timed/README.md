# cachetools-s3-timed

## What it does

`Cache`, `_TimedCache` (including `_Timer`), `TTLCache`, and `TLRUCache` from `tkem/cachetools`
(commit `e1d6511a04d61a819c61691965b5bbdc7511418c`, 464 non-blank lines in scope). Covers time-based
expiration at exact boundaries (`time < expires` vs `==`), atomic timer freezing and nested timer
context entries, manual and auto-advancing clocks, backward clock jumps in `TTLCache`, per-item
`ttu(key, value, time)` expiration and dead-on-arrival overwrites in `TLRUCache`, lazy heap
compaction, iteration with concurrent expiry and modification, shallow copy (shared clock, independent
timer wrapper) and deep copy (independent clock), custom `getsizeof`, and `__missing__` hooks.

## Input format

An ASCII script on stdin, one command per non-empty line, fields separated by single spaces. Every
script starts with an empty unsized `TTLCache(0, ttl=1)` with a manual clock at `t=0` in both active
and saved slots. Values are `<payload>/<size>/<ttl>` (three decimal integers); `None` prints as `none`
and has size `1` (in sized modes) and ttl `0` (in `ttu` modes `val`, `abs`, `kval`).

Commands:

- `new ttl <maxsize> <ttl> <timer_mode> <size_mode> <missing_mode>`
- `new tlru <maxsize> <ttu_mode> <timer_mode> <size_mode> <missing_mode>`
  - `<timer_mode>`: `manual` (time changes only via `tick`/`clock`) or `auto` (every timer read
    increments `time` by 1).
  - `<ttu_mode>` (`tlru` only): `val` (`now + value.ttl`), `key` (`now + key`), `abs` (`value.ttl`),
    or `kval` (`now + key + value.ttl`).
  - `<size_mode>`: `unsized`, `sized`, `subsized`, `subdefault`.
  - `<missing_mode>`: `raise`, `store` (stores `(key, key, 5)`, catching `ValueError`), `nostore`
    (returns `(key, 0, 0)` without storing).
- `tick <delta>`: calls `cache.timer.tick(delta)` (through `_Timer.__getattr__`), prints `t=<time>`.
- `clock <t>`: sets `cache.timer.time = t` (allows jumping forward or backward), prints `t=<time>`.
- `now`: calls `cache.timer()`, prints `now=<val> clock=<time> calls=<timer_calls>`.
- `freeze` / `unfreeze`: enters/exits `cache.timer` context (supports nesting; `unfreeze` at depth 0
  prints `na`).
- `set <k> <p>/<s>/<t>`, `fill <start> <count> <p>/<s>/<t>`, `get <k>`, `get1 <k>`,
  `getd <k> <p>/<s>/<t>`, `del <k>`, `pop <k>`, `popn <k>`, `popd <k> <p>/<s>/<t>`, `popitem`,
  `setdefault1 <k>`, `setdefault <k> <p>/<s>/<t>`, `has <k>`, `len`, `currsize`, `clear`,
  `sizeof <p>/<s>/<t>`, `ttl`, `ttu <k> <p>/<s>/<t> <time>`.
- `expire` / `expireat <t>`: calls `cache.expire()` / `cache.expire(t)`, prints `expired=<k>:<v>,...`
  in the exact order returned.
- `copy` / `dcopy` / `dup` / `ddup` / `swap`: shallow copy (`copy.copy`) and deep copy (`copy.deepcopy`)
  into active or saved slots, and swapping active and saved slots.
- `walk <mode>`: iterates `for k in cache` with `<mode>` in `read` (no mutation), `add` (inserts
  `k + 1000`), `clear` (calls `cache.clear()`), `del` (deletes `k`), or `tick` (ticks clock by 1
  and reads `cache[k]` on each step).
- `raw`: inspects underlying `Cache.__len__`, `Cache.currsize`, clock and counters WITHOUT expiring.
- `summary` / `state`: prints `size`, `max`, `len`, `clock`, `tcalls`, `scalls`, `ttucalls` (and
  live items in insertion order for `state`).
- `drain`: shallow-copies the cache and calls `popitem()` until empty, printing `drain=<k>:<v>,...`.

## Output format

One line per non-empty input line (trailing newline). Errors print `error: KeyError` or
`error: ValueError`.

## Input domain

- At most 100,000 bytes of ASCII text; all integers are canonical decimal integers.
- Keys, timestamps, `ttl`, and value fields are in `[-2^60, 2^60]`; `tick` deltas are in `[-2^45, 2^45]`;
  `maxsize` is in `[-2^60, 2^62 - 1]` so all `time + ttl` and size sums stay strictly inside signed
  64-bit arithmetic.
- Total potential insertions <= 50,000, `fill` counts in `[0, 50000]` with `start + count <= 2^60`,
  at most 5 `walk add` lines, at most 100 `freeze` lines, and potential insertions times whole-cache
  operations (`copy`, `dup`, `state`, `drain`, `walk`; `dcopy` and `ddup` count ten times) <= 500,000.

`domain.py` is the exact machine-checkable definition.

## What is left out

`__repr__`, pickling (`__reduce__`, `__setstate__`), abstract `_TimedCache.expire`, `math.inf` /
`datetime` timers, non-timed eviction policies (`FIFO`, `LFU`, `LRU`, `RR`), and decorators.
