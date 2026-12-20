# pokerkit-s2-lookups

Poker hand strength lookup tables from [pokerkit](https://github.com/uoftcprg/pokerkit) at commit
`5242bb90d39c9a5180df3ce01047f5a7ef25d590`: `Label`, `Entry`, `Lookup`, and all eleven concrete
lookup subclasses (`StandardLookup`, `Standard2Lookup`, `ShortDeckHoldemLookup`,
`EightOrBetterLookup`, `RegularLookup`, `BadugiLookup`, `StandardBadugiLookup`, `KuhnPokerLookup`,
`LeducHoldemLookup`, `RhodeIslandHoldemLookup`, `Numeral211HoldemLookup`).

## Code under test

`src/pokerkit/lookups.py` (whole file except the abstract `Lookup._add_entries` stub at lines
160–162). `src/pokerkit/utilities.py` is included verbatim as a dependency for `Card`, `Rank`,
`Suit`, and `RankOrder`, and is out of scope here.

## Input

One to 20,000 lines of printable ASCII, separated by `\n` (optional trailing `\n`), at most
300,000 bytes. Lookup names are:

`standard`, `standard2`, `short_deck`, `eob`, `regular`, `badugi`, `standard_badugi`, `kuhn`,
`leduc`, `rhode_island`, `numeral211`.

Each line is one command:

| Command | Equivalent call | Output |
|---|---|---|
| `has <L> [<cards>]` | `L.has_entry(cards)` | `1` or `0`, or `error: KeyError` |
| `get <L> [<cards>]` | `L.get_entry(cards)` | `<index> <label>`, or `error: ValueError` / `error: KeyError` |
| `getn <L> [<cards>]` | `L.get_entry_or_none(cards)` | `<index> <label>` or `none`, or `error: ValueError` / `error: KeyError` |
| `cmp <L1> [<c1>] \| <L2> [<c2>]` | compare `L1.get_entry(c1)` and `L2.get_entry(c2)` | `<lt><le><eq><ne><gt><ge> <uniq> <i1> <lbl1> \| <i2> <lbl2>`, or `error: ...` |

In `cmp`, `<lt><le><eq><ne><gt><ge>` are six `0`/`1` digits for `<`, `<=`, `==`, `!=`, `>`, `>=`,
and `<uniq>` is `len({e1, e2})` (`1` if equal, `2` if distinct). If `<cards>` is omitted (no second
space), `cards` is `""`.

## Output

One line per input line, in order, terminated by `\n`. When an operation raises `ValueError` or
`KeyError`, the output line is `error: ValueError` or `error: KeyError` and processing continues.

## Domain

Printable ASCII scripts in the format above, 1 to 20,000 lines, at most 300,000 bytes. Each
`<cards>` string has no `|`, is at most 60 bytes raw, and after replacing `10` with `T` and removing
commas and whitespace has length at most 22 (at most 11 cards, ensuring prime-product hashes stay
below `41^11 < 2^60`, within signed 64-bit integers). Malformed card strings, duplicate cards, and
unknown ranks/suits (`?`) are in the domain. [domain.py](domain.py) is the exact definition.
