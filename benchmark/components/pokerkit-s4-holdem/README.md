# pokerkit-s4-holdem

The poker state engine of [pokerkit](https://github.com/uoftcprg/pokerkit) at commit
`5242bb90d39c9a5180df3ce01047f5a7ef25d590`, playing no-limit Texas hold'em: antes, blinds, straddles
and posts, burning and dealing, betting rounds with the rules for short all-ins, side pots, rake,
several boards, several run-outs, showdown, hand killing, and the division of every pot.

## Code under test

- `src/pokerkit/state.py`: `Pot`, the operation records and `State`, except what no-limit hold'em never
  uses: drawing and discarding, bring-ins, openings by exposed cards, the fixed-limit and pot-limit
  branches, the enumerations at the top of the file and `Street`'s own checks.
- `src/pokerkit/utilities.py`: `min_or_none`, `max_or_none`, `clean_values`, `divmod`, `rake`, `sign`.

`hands.py`, `lookups.py` and the rest of `utilities.py` are needed to run it but are not measured here.

The runner always plays the same game: the standard 52-card deck, `StandardHighHand`, no-limit, four streets
(two cards face down; three on the board; one; one; a card burnt before each but the first), opening by position.

Upstream shuffles in two places with Python's random generator. The runner replaces both:

- The deck is put in the order the script asks for (`deck=`).
- When burnt, mucked and discarded cards are needed again, they keep the order in which upstream
  hands them to its shuffle.

Upstream also issues warnings (for example when a card is dealt that should not be available). They are
advice to the caller, change nothing, and are switched off. The `commentary` argument of operations is never used.

## Input

ASCII lines separated by `\n`. The first line is a `new`. Words are separated by single spaces.

`new [key=value ...]` starts a hand. Each key at most once, in any order:

| Key | Default | Meaning |
|---|---|---|
| `players` | `2` | number of seats, -1 to 30 |
| `stacks`, `antes`, `blinds` | `200`, `0`, `1,2` | starting stacks, antes, blinds or straddles (below) |
| `min` | `2` | the minimum bet of every street |
| `trim` | `1` | `ante_trimming_status` |
| `mode` | `T` | `T` tournament, `C` cash game |
| `boards` | `1` | `starting_board_count`, -1 to 4 |
| `full` | `0` | `full_blind_or_straddle_status` |
| `chip` | `1` | above 1: pots are divided in multiples of this amount, passed as `divmod` |
| `rake` | `-` | `n/d:cap:flag`, passed as `rake`: the share n/d of a pot, at most `cap` (`-`: no cap), only after a flop when `flag` is 1 |
| `auto` | `ACBRHDNSKPL` | the automations, or `.` for none (below) |
| `deck` | `.` | distinct cards such as `AsTd` that are dealt first, in this order; the rest of the deck follows in standard order |

Amounts by seat are one number (the same for everyone), a list (`1,2`; short lists are filled with 0, extra
items ignored; `5,` is a list of one) or a mapping `seat:amount` (`0:1,-1:2`; a negative seat counts from the end).

Automations: `A` antes, `C` bet collection, `B` blinds, `R` card burning, `H` hole dealing, `D` board
dealing, `N` run-out selection, `S` showing or mucking, `K` hand killing, `P` pushing chips, `L` pulling chips.

Operations act on the current hand. Arguments may be left out from the right, and `-` stands for `None`.

| Operation | Method of `State` |
|---|---|
| `ante [seat]` | `post_ante` |
| `collect` | `collect_bets` |
| `blind [seat]` | `post_blind_or_straddle` |
| `burn [cards]` | `burn_card` |
| `hole [cards [seat]]` | `deal_hole` |
| `board [cards]` | `deal_board` |
| `fold`, `call` | `fold`, `check_or_call` |
| `raise [amount]` | `complete_bet_or_raise_to` |
| `runout [count [seat]]` | `select_runout_count` |
| `show [cards [seat]]` | `show_or_muck_hole_cards`; here `1` is `True` and `0` is `False` |
| `kill [seat]` | `kill_hand` |
| `push`, `pull [seat]` | `push_chips`, `pull_chips` |
| `noop` | `no_operate` |

`cards` is `-` (`None`), a number (a count of cards), `.` (an empty string) or a card string, which may be malformed.
`??` is an unknown card.

| Other line | Output |
|---|---|
| `can <operation ...>` | `can 1` or `can 0`: the matching `can_...` method |
| `dump` | the whole state |
| `hands` | for every board: each seat's hand, and the hand the others can see; then `can_win_now` by seat |
| `dealable <count>` | `get_dealable_cards(count)`, `-` for `None` |

## Output

`new` prints `# hand`. After `new` and after each accepted operation there is a line with all operations
that were carried out, automated ones included (`blind 0 1; blind 1 2; hole 0 As 0; ...`, or `nothing`),
and a line with the state:

`on=<status> street= turn= queue=<actor_indices> call= min= pot= max= live=<statuses> bets= stacks= total= pots=<raked>+<unraked>@<seats>|...`

`call`, `min`, `pot` and `max` are the amounts for calling and for raising to. `-` is `None`, `.` an empty list.
A refused operation prints `error: ValueError` and the state line; `show` can also give
`error: AssertionError`, which upstream raises explicitly. A refused `new` prints `error: ValueError`, and
every line up to the next `new` prints `no hand`. `can` prints only its answer (or the `AssertionError`).
When a hand is replaced by the next `new`, and at the end, the state is dumped.

## Domain

[domain.py](domain.py) is the exact definition. At most 300,000 bytes and 5,000 lines. Amounts are whole numbers
of at most 10^12 in size, so that every intermediate value fits in signed 64 bits. A seat named in an operation exists.
Card arguments are at most 120 characters of `0-9A-Za-z?,`. Cards dealt to the board have a known rank.
Run-out counts are 1 to 10. The share of the rake is at most 1 and its denominator at most 1,000. The sum over
hands and `hands` lines of seats × seats × boards, plus the seats for every `show`, is at most 3,000, which keeps
the original below a few seconds.
