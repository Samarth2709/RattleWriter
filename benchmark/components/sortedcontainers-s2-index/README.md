# sortedcontainers-s2-index

The balancing core of `SortedList` from [sortedcontainers](https://github.com/grantjenks/python-sortedcontainers)
at commit `3ac3586`. Values are kept sorted in a list of sublists. A sublist that grows past twice the
load factor is split; one that shrinks to half of it is merged with a neighbour. `_maxes` holds the last
value of every sublist. A tree of sublist lengths, `_index`, turns a position in the whole list into a
(sublist, place) pair and back; it is built only when needed, updated in place by small changes and
dropped when a sublist appears or disappears.

## Code under test

`src/sortedcontainers/sortedlist.py`: `add` and `_expand` (lines 193–259), `_delete`, `_loc`, `_pos` and
`_build_index` (lines 400–692). The runner creates lists by filling in the fields directly. The other
methods and files in `src/` are not exercised.

## Input

One operation per line, fields separated by single spaces. Empty lines are ignored. The script starts with
an empty `SortedList()` (load factor 1000).

| Line | What the runner does | Output line |
|---|---|---|
| `new <load> <sublists>` | starts over with a list that has this load factor, these sublists and no index | `ok` |
| `add <value>` | `add(value)` | `ok` |
| `at <i>` | `_pos(i)` | `<pos> <idx>` |
| `loc <pos> <idx>` | `_loc(pos, idx)`; `idx` may be one past the last place of the sublist | the position |
| `del <i>` | `_delete` of the place `_pos(i)` returns | `<pos> <idx>`, the place deleted |
| `delat <pos> <idx>` | `_delete(pos, idx)` | `ok` |
| `dump` | prints the fields | see below |

Sublists are written `[1,2,3|4,5,6,7]`; `[]` is an empty list.

## Output

One line per non-empty input line. `at` and `del` print `error: IndexError` when `_pos` raises it. `loc` and
`delat` print `none`, and do nothing, when there is no such place. `dump` prints the six fields exactly as
the code leaves them:

```
len=7 load=4 offset=1 index=[7,3,4] maxes=[3,7] lists=[1,2,3|4,5,6,7]
```

`index` is empty when no index is built. `offset` keeps its last value when the index is dropped. When and
whether the index is built, updated or dropped is part of the behaviour under test.

## Domain

- At most 600,000 bytes.
- Every number is a canonical decimal integer (no leading zeros, no `+`, no `-0`). Values fit in signed 64
  bits. `i` lies between −2^62 and 2^62, `pos` and `idx` between 0 and 2^62, the load factor between 4 and
  2^62 − 1 (upstream requires at least 4).
- The sublists of `new` are what upstream's own `_check` accepts: no empty sublist, values in ascending
  order across the whole list (equal values are fine), no sublist longer than twice the load factor, and all
  but the last at least half the load factor (rounded down) long.
- Work: let `size` be the number of values given to the last `new` plus the number of `add` lines since. A
  `new` or `dump` line counts `1 + size`, any other line `1 + size / (load / 2)`, with divisions rounded down.
  The sum is at most 3,000,000.

[domain.py](domain.py) is the exact definition; anything it rejects is never tested.
