# pokerkit-s1-pots

Main-pot and side-pot splitting from [pokerkit](https://github.com/uoftcprg/pokerkit) at commit
`5242bb90d39c9a5180df3ce01047f5a7ef25d590`: `State.pots` and `State.get_effective_ante`, along with
the `Pot` dataclass.

## Code under test

`src/pots.py` is an excerpt of `pokerkit/state.py` containing `Pot` and the relevant fields and
methods of `State`. In-scope lines: `Pot.amount` (128–129), `State.pots` (136–193), and
`State.get_effective_ante` (203–208). `Pot.__post_init__` error paths and `State.player_indices`
are out of scope because in-domain inputs only construct non-negative pots.

## Input

One or more poker tables, ASCII text with `\n` line endings (optional final newline). Each table
starts with a `table` line, followed by 2 to 1,000 `seat` lines, and optionally a `frozen` section:

- `table <trim> <num> <den> <cap>`
  - `<trim>`: `1` if antes are trimmed into normal contributions, `0` if untrimmed (e.g., big blind
    antes shared by all live players).
  - `<num>` and `<den>`: rake fraction `num / den` (`1 <= den <= 1000`, `0 <= num <= den`). The
    house takes `amount * num // den`, clamped to `<cap>` when capped.
  - `<cap>`: `-` (uncapped) or integer `0 .. 10^15`.
- `seat <stack> <put_in> <bet> <live> <ante>`
  - `<stack>`: starting stack (`1 .. 10^12`).
  - `<put_in>`: total chips put in so far (`-payoff`, `0 .. 10^12`).
  - `<bet>`: chips still in front of the player, not yet collected (`0 .. 10^12`).
  - `<live>`: `1` if still in the hand, `0` if folded.
  - `<ante>`: raw ante configured for the seat (`0 .. 10^12`).
- `frozen` (optional, once per table, after all `seat` lines) followed by `0 .. 1000` lines:
  - `pot <raked> <unraked> <players>`: a pre-frozen pot (`<raked>`, `<unraked>` in `0 .. 10^15`;
    `<players>` is `-` or strictly increasing comma-separated seat indices `0 .. N-1`).

## Output

For each input table, in order:

```
table <K>
antes <a_0> <a_1> ... <a_{N-1}>
pot <raked> <unraked> <amount> <players>
...
```

where `<K>` is the number of pots yielded by `state.pots`, `<a_i>` is `state.get_effective_ante(i)`,
and each `pot` line prints `pot.raked_amount`, `pot.unraked_amount`, `pot.amount`, and
comma-separated `pot.player_indices` (or `-` when empty).

## Domain

ASCII inputs of at most 300,000 bytes containing one or more valid tables in the format above.
Every number is a canonical non-negative decimal integer (no leading zeros, no `+` or `-`). Every
table has 2 to 1,000 seats, at least one seat with `live = 1`, and `bet <= put_in <= stack` for
every seat. When `trim = 0`, either nothing has been collected yet (`put_in == bet` for all seats)
or every seat has already contributed at least its effective ante (`put_in - bet >= effective_ante(i)`),
matching pokerkit's table invariant. With at most 1,000 seats and `10^12` chips per seat, total pot
amounts stay below `10^15` and `amount * num` stays below `10^18`, fitting comfortably in signed
64-bit integers. [domain.py](domain.py) is the exact definition.
