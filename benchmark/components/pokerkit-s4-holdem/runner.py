"""Runner for pokerkit-s4-holdem: plays no-limit hold'em hands on pokerkit's State from a script.

See README.md for the input and output format.
"""
import os
import sys
import warnings
from fractions import Fraction
from functools import partial
from math import inf

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

from pokerkit import state as engine  # noqa: E402
from pokerkit.hands import StandardHighHand  # noqa: E402
from pokerkit.state import Automation, BettingStructure, Mode, Opening, State, Street  # noqa: E402
from pokerkit.utilities import Card, Deck, rake  # noqa: E402

AUTOMATIONS = {
    "A": Automation.ANTE_POSTING,
    "C": Automation.BET_COLLECTION,
    "B": Automation.BLIND_OR_STRADDLE_POSTING,
    "R": Automation.CARD_BURNING,
    "H": Automation.HOLE_DEALING,
    "D": Automation.BOARD_DEALING,
    "N": Automation.RUNOUT_COUNT_SELECTION,
    "S": Automation.HOLE_CARDS_SHOWING_OR_MUCKING,
    "K": Automation.HAND_KILLING,
    "P": Automation.CHIPS_PUSHING,
    "L": Automation.CHIPS_PULLING,
}
DEFAULTS = {
    "antes": "0", "blinds": "1,2", "min": "2", "stacks": "200", "players": "2", "trim": "1", "mode": "T",
    "boards": "1", "full": "0", "chip": "1", "rake": "-", "auto": "ACBRHDNSKPL", "deck": ".",
}

# The two places where upstream uses random numbers. The deck is put in the order the script gives;
# cards that come back into the deck keep the order in which upstream hands them to its shuffle.
deck_top = []


def stack_deck(cards):
    top = [c for c in deck_top if c in cards]
    rest = [c for c in cards if c not in top]
    cards.clear()
    cards.extend(top + rest)


engine.shuffle = stack_deck
engine.shuffled = list
warnings.simplefilter("ignore")  # upstream's advice to the dealer is not part of the output


# ---------------------------------------------------------------- reading

def read_values(text):
    """`5` is one number for all, `1,2` a list by seat, `0:1,-1:2` a mapping from seat to amount."""
    if ":" in text:
        return {int(k): int(v) for k, v in (item.split(":") for item in text.split(","))}
    if "," in text:
        return [int(v) for v in text.split(",") if v]
    return int(text)


def read_rake(text):
    """`n/d:cap:flag`: the share n/d of the pot, at most cap (`-` for no cap), only after a flop if flag is 1."""
    share, cap, flag = text.split(":")
    n, d = share.split("/")
    return partial(rake, percentage=Fraction(int(n), int(d)), cap=inf if cap == "-" else int(cap),
                   no_flop_no_drop=flag == "1")


def read_chip(text):
    """Pots are divided in chips of this size; what does not divide is the remainder."""
    chip = int(text)

    def divide(amount, count):
        share = amount // (count * chip) * chip
        return share, amount - share * count
    return divide


def read_cards(text):
    """`-` is None, a number is a count of cards from the top of the deck, `.` is an empty string."""
    if text == "-":
        return None
    if text.lstrip("-").isdigit():
        return int(text)
    return "" if text == "." else text


def read_shown(text):
    return {"0": False, "1": True}[text] if text in ("0", "1") else read_cards(text)


def read_int(text):
    return None if text == "-" else int(text)


def new_state(args):
    opts = dict(DEFAULTS)
    opts.update(a.split("=") for a in args)
    deck_top[:] = Card.clean(read_cards(opts["deck"]))
    street = partial(Street, draw_status=False, opening=Opening.POSITION,
                     min_completion_betting_or_raising_amount=int(opts["min"]),
                     max_completion_betting_or_raising_count=None)
    extra = {}
    if opts["chip"] != "1":
        extra["divmod"] = read_chip(opts["chip"])
    if opts["rake"] != "-":
        extra["rake"] = read_rake(opts["rake"])
    return State(
        tuple(AUTOMATIONS[c] for c in opts["auto"] if c != "."),
        Deck.STANDARD,
        (StandardHighHand,),
        (
            street(False, (False, False), 0),
            street(True, (), 3),
            street(True, (), 1),
            street(True, (), 1),
        ),
        BettingStructure.NO_LIMIT,
        opts["trim"] == "1",
        read_values(opts["antes"]),
        read_values(opts["blinds"]),
        0,
        read_values(opts["stacks"]),
        int(opts["players"]),
        mode=Mode.CASH_GAME if opts["mode"] == "C" else Mode.TOURNAMENT,
        starting_board_count=int(opts["boards"]),
        full_blind_or_straddle_status=opts["full"] == "1",
        **extra,
    )


# operation: (method, can-method, readers of the arguments)
OPERATIONS = {
    "ante": ("post_ante", "can_post_ante", (read_int,)),
    "collect": ("collect_bets", "can_collect_bets", ()),
    "blind": ("post_blind_or_straddle", "can_post_blind_or_straddle", (read_int,)),
    "burn": ("burn_card", "can_burn_card", (read_cards,)),
    "hole": ("deal_hole", "can_deal_hole", (read_cards, read_int)),
    "board": ("deal_board", "can_deal_board", (read_cards,)),
    "fold": ("fold", "can_fold", ()),
    "call": ("check_or_call", "can_check_or_call", ()),
    "raise": ("complete_bet_or_raise_to", "can_complete_bet_or_raise_to", (read_int,)),
    "runout": ("select_runout_count", "can_select_runout_count", (read_int, read_int)),
    "show": ("show_or_muck_hole_cards", "can_show_or_muck_hole_cards", (read_shown, read_int)),
    "kill": ("kill_hand", "can_kill_hand", (read_int,)),
    "push": ("push_chips", "can_push_chips", ()),
    "pull": ("pull_chips", "can_pull_chips", (read_int,)),
    "noop": ("no_operate", "can_no_operate", ()),
}


# ---------------------------------------------------------------- writing

def num(x):
    return "-" if x is None else str(int(x))


def nums(xs):
    return ",".join(map(num, xs)) or "."


def bits(xs):
    return "".join("1" if x else "0" for x in xs) or "."


def cards(xs):
    return "".join(map(repr, xs)) or "."


FIELDS = {
    "AntePosting": ("ante", (("player_index", num), ("amount", num))),
    "BetCollection": ("collect", (("bets", nums), ("total_bets", num))),
    "BlindOrStraddlePosting": ("blind", (("player_index", num), ("amount", num))),
    "CardBurning": ("burn", (("card", repr),)),
    "HoleDealing": ("hole", (("player_index", num), ("cards", cards), ("statuses", bits))),
    "BoardDealing": ("board", (("cards", cards),)),
    "Folding": ("fold", (("player_index", num),)),
    "CheckingOrCalling": ("call", (("player_index", num), ("amount", num))),
    "CompletionBettingOrRaisingTo": ("raise", (("player_index", num), ("amount", num))),
    "RunoutCountSelection": ("runout", (("player_index", num), ("runout_count", num))),
    "HoleCardsShowingOrMucking": ("show", (("player_index", num), ("hole_cards", cards))),
    "HandKilling": ("kill", (("player_index", num),)),
    "ChipsPushing": ("push", (("amounts", nums), ("total_amount", num), ("pot_index", num), ("board_index", num),
                              ("hand_type_index", num))),
    "ChipsPulling": ("pull", (("player_index", num), ("amount", num))),
    "NoOperation": ("noop", ()),
}


def show_operation(op):
    name, fields = FIELDS[type(op).__name__]
    return " ".join([name] + [show(getattr(op, field)) for field, show in fields])


def show_pots(s):
    return "|".join("%d+%d@%s" % (p.raked_amount, p.unraked_amount, nums(p.player_indices)) for p in s.pots) or "."


def show_state(s):
    """The line printed after every operation."""
    return " ".join((
        "on=" + num(s.status),
        "street=" + num(s.street_index),
        "turn=" + num(s.turn_index),
        "queue=" + nums(s.actor_indices),
        "call=" + num(s.checking_or_calling_amount),
        "min=" + num(s.min_completion_betting_or_raising_to_amount),
        "pot=" + num(s.pot_completion_betting_or_raising_to_amount),
        "max=" + num(s.max_completion_betting_or_raising_to_amount),
        "live=" + bits(s.statuses),
        "bets=" + nums(s.bets),
        "stacks=" + nums(s.stacks),
        "total=" + num(s.total_pot_amount),
        "pots=" + show_pots(s),
    ))


def dump(s, out):
    """The whole observable state."""
    out.append("setup antes=%s blinds=%s stacks=%s players=%d streets=%s boards=%s types=%s" % (
        nums(s.antes), nums(s.blinds_or_straddles), nums(s.starting_stacks), s.player_count, nums(s.street_indices),
        nums(s.board_indices), nums(s.hand_type_indices)))
    for i in s.player_indices:
        out.append("seat %d payoff=%d hole=%s up=%s seen=%s down=%s open=%s stack=%d ante=%d blind=%d" % (
            i, s.payoffs[i], cards(s.hole_cards[i]), bits(s.hole_card_statuses[i]),
            cards(s.get_censored_hole_cards(i)), cards(s.get_down_cards(i)), cards(s.get_up_cards(i)),
            s.get_effective_stack(i), s.get_effective_ante(i), s.get_effective_blind_or_straddle(i)))
    out.append("board %s" % ("/".join(map(cards, s.board_cards)) or "."))
    for i in s.board_indices:
        out.append("board %d %s" % (i, cards(s.get_board_cards(i))))
    out.append("deck %s" % cards(s.deck_cards))
    out.append("burnt=%s mucked=%s discarded=%s reserved=%s" % (
        cards(s.burn_cards), cards(s.mucked_cards), "/".join(map(cards, s.discarded_cards)), cards(s.reserved_cards)))
    out.append("inplay=%s away=%s" % (cards(s.cards_in_play), cards(s.cards_not_in_play)))
    out.append("posting antes=%s next=%s blinds=%s next=%s collect=%d" % (
        bits(s.ante_posting_statuses), nums(s.ante_poster_indices), bits(s.blind_or_straddle_posting_statuses),
        nums(s.blind_or_straddle_poster_indices), s.bet_collection_status))
    out.append("dealing burn=%d hole=%s next=%s board=%s next=%s" % (
        s.card_burning_status, "/".join(map(bits, s.hole_dealing_statuses)), num(s.hole_dealee_index),
        nums(s.board_dealing_counts), num(s.board_dealing_count)))
    out.append("betting opener=%s actor=%s raise=%d count=%d acted=%s shorts=%s" % (
        num(s.opener_index), num(s.actor_index), s.completion_betting_or_raising_amount,
        s.completion_betting_or_raising_count, nums(sorted(s.acted_player_indices)),
        nums(s.consecutive_short_all_in_amounts)))
    out.append("showdown allin=%d folded=%d selectors=%s runouts=%s selected=%d return=%s/%s queue=%s next=%s" % (
        s.all_in_status, s.folded_status, nums(s.runout_count_selector_indices), num(s.runout_count),
        s.runout_count_selection_flag, num(s.street_return_index), num(s.street_return_count),
        nums(s.showdown_indices), num(s.showdown_index)))
    out.append("payout kill=%s next=%s pull=%s next=%s pushed=%d amounts=%s" % (
        bits(s.hand_killing_statuses), nums(s.hand_killing_indices), bits(s.chips_pulling_statuses),
        nums(s.chips_pulling_indices), s.total_pushed_amount, nums(s.pot_amounts)))


def show_hand(hand):
    return "-" if hand is None else "%d:%r" % (hand.entry.index, hand)


def show_hands(s, out):
    """Every hand on every board, what the table can see of it, and whether it can still win."""
    for b in s.board_indices:
        for t in s.hand_type_indices:
            full = [show_hand(s.get_hand(i, b, t)) for i in s.player_indices]
            seen = [show_hand(h) for h in s.get_up_hands(b, t)]
            out.append("hands %d %d full=%s seen=%s" % (b, t, ",".join(full), ",".join(seen)))
    out.append("win %s" % bits(s.can_win_now(i) for i in s.player_indices))


def main():
    lines = sys.stdin.buffer.read().decode("ascii").split("\n")
    if lines[-1] == "":
        lines.pop()
    out = []
    s = None
    for line in lines:
        name, *args = line.split(" ")
        if name == "new":
            if s is not None:
                dump(s, out)
                s = None
            out.append("# hand")
            try:
                s = new_state(args)
            except ValueError:
                out.append("error: ValueError")
                continue
            done = 0
        elif s is None:
            out.append("no hand")
            continue
        elif name == "dump":
            dump(s, out)
            continue
        elif name == "hands":
            show_hands(s, out)
            continue
        elif name == "dealable":
            out.append("dealable " + cards(s.get_dealable_cards(read_int(args[0]))))
            continue
        else:
            asking = name == "can"
            if asking:
                name, *args = args
            method, can_method, readers = OPERATIONS[name]
            values = [read(arg) for read, arg in zip(readers, args)]
            # State raises AssertionError on purpose in one place, for `show`; anywhere else it would be a bug
            errors = (ValueError, AssertionError) if name == "show" else ValueError
            try:
                if asking:
                    out.append("can " + num(getattr(s, can_method)(*values)))
                    continue
                getattr(s, method)(*values)
            except errors as exc:
                out.append("error: " + type(exc).__name__)
                if not asking:
                    out.append(show_state(s))
                continue
        out.append("; ".join(map(show_operation, s.operations[done:])) or "nothing")
        done = len(s.operations)
        out.append(show_state(s))
    if s is not None:
        dump(s, out)
    sys.stdout.buffer.write(("\n".join(out) + "\n").encode("ascii"))


if __name__ == "__main__":
    main()
