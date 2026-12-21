# patricia-s2-insert

Insertion in [patricia_tree](https://github.com/sile/patricia_tree) at commit `f959e44`: a radix tree that keeps each node
(flags, label, value, first child, next sibling) in one heap block laid out by hand.

## Code under test

`src/node.rs` is an excerpt of upstream's `src/node.rs` with everything insertion needs. Planted bugs go in `insert`,
`new_with_boundary`, `split_at`, `set_value`, `set_child`, `set_sibling`, `take_value`, `take_child`, `take_sibling`, `flags`,
`set_flags` and the offset functions. The small accessors, `Flags` and `Drop` are support code; they are needed too, but not
measured. `src/keys.rs` is an excerpt of `src/lib.rs`: how byte keys and string keys are compared and cut.

`alloc_check.rs` only checks that upstream's unsafe code frees what it allocates. It has no effect on the output and is not
part of the program to port.

## Input

The first line is `bytes` or `str`, the kind of key. The tree starts empty. Then one operation per line:

| Line | Output |
|---|---|
| `insert <key> <value>` | `new`, or `old <value>` with the value that was replaced |
| `dump` | the nodes of the tree, then `end` |

Keys are lower-case hex, `-` for the empty key. Values are signed 64-bit decimal integers.

## Output of `dump`

One line per node: `<depth> <flags> <label> <value>`. The label is hex (`-` when empty) and the value is `none` when the node has
none. The root comes first, with depth 0 and an empty label. After each node come its child, at depth + 1, with everything below it,
and then its sibling, at the same depth. `flags` is the node's flag byte in decimal: 1 room for a value, 2 has a value, 4 room for
a child, 8 has a child, 16 room for a sibling, 32 has a sibling.

```
0 12 - none
1 60 6261 none
2 51 72 2
2 3 7a 3
1 3 666f6f 1
end
```

The shape is part of the behaviour. A label holds at most 255 bytes: a longer key becomes a chain of nodes. For `str` keys a label
never ends inside a character, so `あ` (e38182) and `い` (e38184) share nothing, while as `bytes` they share two bytes.

## Domain

- At most 2,000,000 bytes. The last newline is optional; there are no empty lines.
- With `str`, every key is valid UTF-8.
- Depth: upstream recurses once per link from a node to its first child or next sibling, so the longest path is limited. For a key
  `k` add up: 2 + `len(k)` / 126 rounded down; for each place in `k` where a smaller key leaves it (ends there or goes on with a
  smaller character), 1 + the number of different smaller ways to go on (ending counts as one); for each place where a larger key
  leaves it, 1. The sum is at most 3,000 for every key.
- Work: each `insert` adds that largest sum + 40 + 2 `len(key)`; each `dump` adds 10 plus 40 + 2 `len(key)` for every `insert` before it.
  The total is at most 20,000,000.

[domain.py](domain.py) is the exact definition; anything it rejects is never tested.

## Build

`cargo build --release --offline`, Rust 1.85 or later. No dependencies.
