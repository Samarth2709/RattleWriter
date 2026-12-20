# cachetools-s2-lfu

`LFUCache` from [cachetools](https://github.com/tkem/cachetools) at commit `e1d6511`, with its base
class `Cache`. The cache holds at most `maxsize` units. When a new item does not fit, it evicts the
key with the lowest use count; among those, the one touched longest ago.

## Code under test

`src/cachetools/__init__.py`: class `Cache` (lines 28–185) and class `LFUCache` (lines 226–340),
without `__repr__` and without pickling support (`_Link.__reduce__`, `__setstate__`). The other
classes and files in `src/` are not exercised.

## Input

The first line creates the cache:

- `new <maxsize>`: every value has size 1.
- `new <maxsize> sized`: a value's size is the value itself.

Each following non-empty line is one operation. `k`, `v` and `d` are integers.

| Line | Python equivalent | Output line |
|---|---|---|
| `set k v` | `cache[k] = v` | `ok` |
| `get k` | `cache[k]` | the value |
| `getd k d` | `cache.get(k, d)` | the value or `d` |
| `del k` | `del cache[k]` | `ok` |
| `pop k` | `cache.pop(k)` | the value |
| `popd k d` | `cache.pop(k, d)` | the value or `d` |
| `popitem` | `cache.popitem()` | `k v` |
| `setdefault k v` | `cache.setdefault(k, v)` | the value now stored |
| `has k` | `k in cache` | `1` or `0` |
| `len` | `len(cache)` | the count |
| `clear` | `cache.clear()` | `ok` |
| `copy` | `cache = copy.copy(cache)` | `ok` |
| `state` | | `size=<currsize> max=<maxsize> keys=<k,k,...>` in iteration order |
| `drain` | pop items from a copy until it is empty | `drain=<k:v,k:v,...>` in eviction order |

## Output

One line per input line, starting with the `new` line (`ok`). An operation that raises prints
`error: KeyError` or `error: ValueError` and the script continues. If `new` raises, the output is
the single line `error: ValueError`.

## Domain

Scripts in the format above, at most 100,000 bytes. Every number is a canonical decimal integer (no
leading zeros, no `+`, no `-0`) that fits in signed 64 bits. In a sized cache `maxsize` is below 2^62,
so no sum of two sizes leaves signed 64 bits. To bound the running time, the number of `set` and
`setdefault` lines times the number of `state`, `drain` and `copy` lines is at most 1,000,000.
[domain.py](domain.py) is the exact definition; anything it rejects is never tested.
