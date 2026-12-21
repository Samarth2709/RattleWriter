# patricia-s4-full

The whole [patricia_tree](https://github.com/sile/patricia_tree) crate at commit `f959e44`: maps and sets on a radix tree that
keeps each node (flags, label, value, first child, next sibling) in one heap block laid out by hand. Keys are byte strings or UTF-8
strings.

## Code under test

`src/` holds upstream's files byte for byte: `lib.rs` (how keys are compared and cut), `node.rs`, `tree.rs`, `map.rs`, `set.rs`. Left out:
serialization (`serialization.rs` is not shipped) and code compiled only for it or for tests.

Support files that are not part of the program to port: `alloc_check.rs` only checks that upstream's unsafe code frees what it allocates.
`keys/Cargo.toml` compiles `src/lib.rs` as it is, for the key traits; the runner includes the other files itself, so that it can reach the
nodes it prints. Neither has any effect on the output.

## Input

The first line is `bytes` or `str`, the kind of key. There are eight maps, `0` to `7`, from keys to signed 64-bit integers, and eight
sets, also `0` to `7`; all start empty. Then one operation per line, fields separated by one space. Keys are lower-case hex, `-` for the
empty key. `M` and `T` are slots, `K` a key, `V` a value, `N` a number.

| Line | Method | Output |
|---|---|---|
| `new M` | `default` | `ok` |
| `insert M K V` | `insert` | the value replaced, or `none` |
| `remove M K` | `remove` | the value removed, or `none` |
| `get M K` | `get` | the value, or `none` |
| `put M K V` | writes `V` through `get_mut` | the value before, or `none` |
| `has M K` | `contains_key` | `true` or `false` |
| `len M` | `len`, `is_empty` | `<length> <true or false>` |
| `clear M` | `clear` | `ok` |
| `clone M T` | a clone of `M` into `T` | `ok` |
| `collect M K V K V ...` | a map collected from the pairs | `ok` |
| `extend M K V K V ...` | `extend` | `ok` |
| `split M K T` | `split_by_prefix`; the part split off goes to `T` (which may be `M`) | `<length of M> <length of the part>` |
| `lcp M K` | `longest_common_prefix_len` | the length in bytes |
| `longest M K` | `get_longest_common_prefix` | `<key> <value>`, or `none` |
| `putlongest M K V` | writes `V` through `get_longest_common_prefix_mut` | `<key> <value before>`, or `none` |
| `iter M` | `iter` | a line `<key> <value>` each, `end` |
| `itermut M V` | `iter_mut`, setting every value to `V` | the same, with the values before |
| `keys M` | `keys` | a line `<key>` each, `end` |
| `values M` | `values` | a line `<value>` each, `end` |
| `valuesmut M V` | `values_mut`, setting every value to `V` | the values before, `end` |
| `into M N` | `into_iter`, stopped after `N` entries; `M` becomes empty | as `iter` |
| `prefix M K` | `iter_prefix` | as `iter` |
| `putprefix M K V` | `iter_prefix_mut`, setting every value to `V` | as `itermut` |
| `prefixes M K` | `common_prefixes` | as `iter` |
| `prefixvalues M K`, `owned M K` | `common_prefix_values`, `common_prefix_values_owned` | as `values` |
| `dump M` | shows the nodes | see below |
| `debug M` | the `Debug` form (only with `bytes`) | such as `{[102, 111]: 1, []: -2}` |

Sets have `snew`, `sinsert S K` and `sremove S K` (`true` or `false`), `shas`, `slen`, `sclear`, `sclone`, `scollect S K K ...`,
`sextend S K K ...`, `ssplit`, `slcp`, `slongest` (the key), `siter`, `sinto`, `sprefix` (a key per line, `end`), `sdump` (with 1 for a
value) and `sdebug` (such as `{[102, 111], []}`).

## Output of `dump`

One line per node: `<depth> <flags> <label> <value>`, then `end`. The root comes first, with depth 0. After each node come its child, at
depth + 1, with everything below it, and then its sibling, at the same depth. `flags` is the node's flag byte in decimal: 1 room for a
value, 2 has a value, 4 room for a child, 8 has a child, 16 room for a sibling, 32 has a sibling. Taking something out of a node leaves
the room for it; room is added only when a node is built again.

The shape is part of the behaviour. A label holds at most 255 bytes: a longer one becomes a chain of nodes. For `str` keys a label never
ends inside a character, so `あ` (e38182) and `い` (e38184) share nothing, while as `bytes` they share two bytes.

What upstream does is the reference, also where it looks odd. After `split M - T` the entries in `T` sit below a node with an empty label,
so the entry with the empty key is listed by `iter T` but not found by `get T -`, and `insert T - 1` adds a second one.

## Domain

- At most 2,000,000 bytes. The last newline is optional; there are no empty lines.
- With `str`, every key is valid UTF-8, and `debug` and `sdebug` are not used.
- `N` is at most 999,999,999.
- Depth: upstream recurses once per link from a node to its first child or next sibling, so the longest path is limited. Take all keys
  that any line adds to any map or set, and the prefixes given to `split` and `ssplit`. For each key `k` add up: 2 + `len(k)` / 126 rounded
  down; for each place in `k` where a smaller key leaves it (ends there or goes on with a smaller character), 1 + the number of different
  smaller ways to go on (ending counts as one); for each place where a larger key leaves it, 1. The largest sum plus 3 for every `split`
  and `ssplit` line is at most 3,000.
- Total work is limited: operations times that sum, plus the size of everything printed, at most about 20,000,000.

[domain.py](domain.py) is the exact definition; anything it rejects is never tested.

## Build

`cargo build --release --offline`, Rust 1.85 or later. No dependencies outside this directory.
