# cachetools-s2-policies

## What it does

`Cache`, `FIFOCache`, `LRUCache`, and `RRCache` from `tkem/cachetools` (commit
`e1d6511a04d61a819c61691965b5bbdc7511418c`, 240 non-blank lines in scope). Covers bounded cache
storage, custom per-value sizes (`getsizeof` parameter or subclass override), custom `__missing__`
hooks (and verifying `get`/`pop`/`setdefault` bypass `__missing__`), shallow copying (`__copy__`),
in-place updates during iteration, and three concrete eviction policies:

- `FIFOCache`: evicts oldest inserted/updated key (`__setitem__` moves existing keys to the end).
- `LRUCache`: evicts least recently used key (`__getitem__` and `__setitem__` move keys to the end).
- `RRCache`: evicts a key selected by a pluggable `choice(keys)` function over an O(1) swap-with-last
  key list.

## Input format

An ASCII script on stdin, one command per non-empty line, fields separated by single spaces. Every
script starts with an empty unsized `FIFOCache(0)` in both the active cache slot and a saved slot.
Values are `<payload>/<size>` (two decimal integers); `None` (returned by 1-arg `get`/`setdefault`
or 2-arg `pop(k, None)`) prints as `none` and has size `1` in sized modes.

Commands:

- `new <kind> <maxsize> <size_mode> <missing_mode>` (for `<kind>` in `base`, `fifo`, `lru`)
- `new rr <maxsize> <size_mode> <missing_mode> <choice_mode>`
  - `<size_mode>`: `unsized` (`getsizeof=None`), `sized` (`getsizeof=measure`), `subsized` (subclass
    overriding `getsizeof`), `subdefault` (that subclass with `getsizeof=Cache.getsizeof`).
  - `<missing_mode>`: `raise` (default `Cache.__missing__`), `store` (`__missing__` attempts to store
    `(key, key)` and returns it even on `ValueError`), `nostore` (`__missing__` returns `(key, 0)`
    without storing).
  - `<choice_mode>` (`rr` only): `first` (`seq[0]`), `last` (`seq[-1]`), `mid` (`seq[len(seq)//2]`),
    `min`, `max`, `bad` (raises `ValueError`), or `default` (`random.choice`, restricted to unsized
    `maxsize <= 1` so it is deterministic).
- `set <key> <payload>/<size>`: `cache[key] = (payload, size)`.
- `fill <start_key> <count> <payload>/<size>`: sets `start_key .. start_key + count - 1`; stops on
  first error with `error: <Kind> at=<i>`.
- `get <key>`: `cache[key]` (invokes `__missing__` on miss; updates recency in `lru`).
- `get1 <key>` / `getd <key> <p>/<s>`: `cache.get(key)` / `cache.get(key, val)`.
- `del <key>`: `del cache[key]`.
- `pop <key>` / `popn <key>` / `popd <key> <p>/<s>`: `cache.pop(key)` / `cache.pop(key, None)` /
  `cache.pop(key, val)`.
- `popitem`: `cache.popitem()`, prints `<key> <val>`.
- `setdefault1 <key>` / `setdefault <key> <p>/<s>`: `cache.setdefault(key)` / `cache.setdefault(key, val)`.
- `has <key>` / `len` / `clear` / `sizeof <p>/<s>` / `choice`.
- `copy`: replaces active cache with `copy.copy(cache)`.
- `dup`: stores `copy.copy(cache)` in the saved slot; `swap`: swaps active and saved slots.
- `walk <delta>`: iterates `for k in cache`, XORs each non-None payload with `<delta>` in place,
  and prints `walk=<k1>,<k2>,...`.
- `summary`: prints `size=<currsize> max=<maxsize> len=<len> calls=<sizeof_calls>`.
- `state`: prints `size=... max=... len=... calls=... items=<k>:<v>,...` in dict insertion order
  (reads values via `Cache.__getitem__` so `state` does not disturb LRU order).
- `drain`: copies the cache and calls `popitem()` until empty, printing `drain=<k>:<v>,...`.

## Output format

One line per non-empty input line (trailing newline). Errors print `error: KeyError` or
`error: ValueError`.

## Input domain

- At most 100,000 bytes of ASCII text; all integers are canonical decimal signed 64-bit integers.
- In `sized` and `subsized` modes, `maxsize < 2^62`.
- For `rr` with `choice_mode == default`, `size_mode == unsized` and `maxsize <= 1`.
- Total potential insertions (`set`, `setdefault`, `setdefault1`, `get`, plus `fill` counts) <= 50,000,
  `fill` counts in `[0, 50000]` with keys staying in signed 64 bits, and potential insertions times
  whole-cache operations (`state`, `drain`, `copy`, `dup`, `walk`) <= 500,000.

`domain.py` is the exact machine-checkable definition.

## What is left out

`Cache.__repr__`, `LFUCache` (covered by `cachetools-s2-lfu`), timed caches (`TTLCache`, `TLRUCache`),
decorators, `keys.py`, `func.py`, `math.inf` maxsize, and pickling.
