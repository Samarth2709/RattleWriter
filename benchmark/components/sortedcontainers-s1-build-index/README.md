# sortedcontainers-s1-build-index

`SortedList._build_index` from [sortedcontainers](https://github.com/grantjenks/python-sortedcontainers)
at commit `3ac3586`. A sorted list keeps its values in a list of sublists. To turn a position into a
sublist and back, it builds a tree of sublist lengths: the leaves are the lengths, each parent is the
sum of its two children, and the whole tree is stored in one array, root first.

## Code under test

`src/sortedcontainers/sortedlist.py`, lines 626–692: the method `_build_index`. Nothing else in `src/`
matters here except that a new `SortedList` starts with an empty `_index` and `_offset` 0.

## Input

Each non-empty line lists the lengths of the sublists of one sorted list, in order, separated by single
spaces. Empty lines are ignored.

```
3 2 4 5
```

## Output

One line per non-empty input line: the offset of the first leaf in the array, and the array itself.

```
offset=3 index=[14,5,9,3,2,4,5]
```

The array is what upstream leaves in `_index`, including the zeros that pad the row above the leaves
to a power of two. The leaves themselves are not padded:

```
3 5 4 5 6     ->     offset=7 index=[23,17,6,8,9,6,0,3,5,4,5,6]
```

All lines go through the same `SortedList` object, one after the other, with its `_index` emptied in
between, as upstream does before it rebuilds the index. The result of a line depends on that line only.

## Domain

At most 600,000 bytes. A line holds one or more lengths; each is a canonical decimal integer (no leading
zeros, no sign), at least 1. The sum of a line is at most 2^63 − 1. A line may hold as many lengths as
fit. [domain.py](domain.py) is the exact definition; anything it rejects is never tested.

The code computes a power of two with `2 ** (int(log(n - 1, 2)) + 1)` in floating point. For every size
in the domain the result is exact: the smallest power of two that is at least `n`.

## Left out

Empty sublists and a list without sublists: callers never build an index for them.
