# cachetools-s1-setitem

## What it does

An excerpt of `Cache` from `tkem/cachetools` (commit `e1d6511a04d61a819c61691965b5bbdc7511418c`), scoped
to `Cache.__init__` and `Cache.__setitem__`. It handles bounded cache initialization, optional custom
size functions (passed via parameter or overridden on a subclass), and both unsized and sized insertion
paths including size validation, eviction loops, replacement growth/shrinkage, and self-eviction during
replacement.

The runner provides a minimal `Cache` subclass (`EvictCache`) whose `popitem()` removes the oldest key
in insertion order and logs evicted entries so that every eviction triggered by `__setitem__` is
observable.

## Input format

An ASCII script on stdin, one command per non-empty line, fields separated by single spaces. Every
script begins with an empty unsized cache of `maxsize = 0`. Values are formatted as `<payload>/<size>`
where both fields are decimal integers; in sized modes the size function returns `<size>` and counts
each call, while in unsized modes `Cache.getsizeof` is used (always returning `1`, never called during
`__setitem__`).

Commands:

- `new <maxsize>` or `new <maxsize> <mode>`: replace the current cache with a new one. `<mode>` is
  `unsized` (default, `EvictCache(maxsize)`), `sized` (`EvictCache(maxsize, getsizeof=measure)`),
  `subsized` (subclass overriding `getsizeof`, called with `getsizeof=None`), or `subdefault` (that
  same subclass called with `getsizeof=Cache.getsizeof`). If `maxsize < 0`, prints `error: ValueError`
  and leaves the previous cache unchanged.
- `set <key> <payload>/<size>`: assign `cache[key] = (payload, size)`. Prints `ok`, or
  `ok evicted=<k1>:<p1>/<s1>,...` if `popitem()` was called, or `error: ValueError`.
- `fill <start_key> <count> <payload>/<size>`: assign keys `start_key .. start_key + count - 1` to
  `(payload, size)`. Stops on the first error and prints `error: <Kind> at=<i>`; otherwise prints
  `ok evicted=<total_evictions>`.
- `get <key>`: prints `<payload>/<size>` or `error: KeyError`.
- `del <key>`: deletes `key` and prints `ok` or `error: KeyError`.
- `has <key>`: prints `1` if `key` is in the cache, `0` otherwise.
- `len`: prints `len(cache)`.
- `sizeof <payload>/<size>`: prints `cache.getsizeof((payload, size))`.
- `summary`: prints `size=<currsize> max=<maxsize> len=<len> calls=<sizeof_calls>`.
- `state`: prints `size=<currsize> max=<maxsize> len=<len> calls=<sizeof_calls> items=<k>:<p>/<s,...>`
  in insertion order.

## Output format

One line per non-empty input line (always ending with a trailing newline; an empty script outputs a
single newline). Errors print `error: KeyError` or `error: ValueError`.

## Input domain

- At most 100,000 bytes of ASCII text.
- Every integer (`maxsize`, `key`, `payload`, `size`, `count`) is a canonical decimal integer in signed
  64-bit range (`-2^63 <= n < 2^63`, no leading zeros or `+`).
- In `sized` and `subsized` modes, `maxsize < 2^62` so no intermediate sum of two sizes overflows signed
  64-bit integers.
- `fill` requires `0 <= count <= 50,000` and `start_key + count <= 2^63`.
- Total insertions (`set` lines plus `fill` counts) are at most 50,000, and total insertions times
  `state` lines is at most 500,000.

`domain.py` is the exact machine-checkable definition.

## What is left out

`Cache.__repr__`, `Cache.__copy__`, `Cache.get`, `Cache.pop`, `Cache.setdefault`, `Cache.clear`,
`__missing__` overrides, floating-point `math.inf` maxsize, pickling, and eviction policies (tested in
larger components).
