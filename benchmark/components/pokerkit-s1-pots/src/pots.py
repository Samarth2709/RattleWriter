"""Excerpt of pokerkit/state.py at commit 5242bb9: the class ``Pot`` and, of the class ``State``,
the property ``pots``, the method ``get_effective_ante`` and the attributes they read.

Glue, not from upstream: this docstring and the imports. Every line below them is an upstream line.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field


# End of the glue.


@dataclass
class Pot:
    """The class for pots.

    Each pot amount is composed of the raked and the unraked amounts and
    belongs to a set of players.

    :param raked_amount: The raked amount. For more details, please
                         refer to
                         :attr:`pokerkit.state.Pot.raked_amount`.
    :param unraked_amount: The unraked amount. For more details, please
                           refer to
                           :attr:`pokerkit.state.Pot.unraked_amount`.
    :param player_indices: The player indices. For more details, please
                           refer to
                           :attr:`pokerkit.state.Pot.player_indices`.
    :raises ValueError: If the arguments are invalid.
    """

    raked_amount: int
    """The raked amount (from the original amount
    :attr:`pokerkit.state.Pot`).

    This value must be non-negative.
    """
    unraked_amount: int
    """The unraked amount (remaining from the original amount
    :attr:`pokerkit.state.Pot`).

    This vealue must be non-negative.
    """
    player_indices: tuple[int, ...]
    """The player indices of those who are eligible to win.

    This means that they contributed to this pot and they are still
    active (i.e., in the hand).
    """

    def __post_init__(self) -> None:
        if self.raked_amount < 0:
            raise ValueError(
                f'The raked amount {self.raked_amount} is negative.',
            )
        elif self.unraked_amount < 0:
            raise ValueError(
                f'The unraked amount {self.unraked_amount} is negative.',
            )

    @property
    def amount(self) -> int:
        """Return the pot amount.

        This is the sum of the pot's raked and unraked portions.

        :return: The pot amount.
        """
        return self.raked_amount + self.unraked_amount


@dataclass
class State:
    ante_trimming_status: bool
    """The ante trimming status.

    It denotes whether or not to activate the ``trimming`` behavior
    during bet collection immediately after the antes are posted.

    Usually, if you want uniform antes, set this to ``True``.  If you
    want non-uniform antes like big blind antes, set this to ``False``.
    """
    player_count: int
    """The number of players.

    This value must be at least ``2``.
    """
    antes: tuple[int, ...] = field(init=False)
    """The antes.

    This value is the "interpreted" version of the "raw" antes.
    """
    starting_stacks: tuple[int, ...] = field(init=False)
    """The starting stacks.

    This value is the "interpreted" version of the "raw" starting
    stacks.
    """
    statuses: list[bool] = field(default_factory=list, init=False)
    """The player statuses.

    If the corresponding item is ``True``, the player at that index is
    still "in the hand".
    """
    bets: list[int] = field(default_factory=list, init=False)
    """The player bets."""
    payoffs: list[int] = field(default_factory=list, init=False)
    """The player payoffs.

    Note that a ``payoff = stack - starting_stack`` for each player at
    the end of the hand.

    Negated versions of these values can be thought of as contributions
    to the hand by the individual players.
    """

    @property
    def player_indices(self) -> range:
        """Return the player indices.

        :return: The player indices.
        """
        return range(self.player_count)

    @property
    def pots(self) -> Iterator[Pot]:
        """Return the list of main and side pots (if any).

        The first pot (if any) is the main pot of this game. The
        subsequent pots are side pots (in the order they are formed).
        :return: The list of main and side pots (if any).
        """
        if self._pots is not None:
            yield from self._pots

            return
        elif sum(self.payoffs) == -sum(self.bets):
            return

        contributions = []
        pending_contributions = []
        amount = 0

        for i in self.player_indices:
            assert self.payoffs[i] <= 0

            contributions.append(-self.payoffs[i] - self.bets[i])
            pending_contributions.append(-self.payoffs[i])

        if not self.ante_trimming_status:
            amount = 0

            for i in self.player_indices:
                ante = self.get_effective_ante(i)
                amount += ante
                contributions[i] -= ante
                pending_contributions[i] -= ante

        previous_contribution = 0
        pots = list[Pot]()

        for contribution in sorted(set(contributions)):
            player_indices = []

            for i in self.player_indices:
                if contributions[i] >= contribution:
                    amount += contribution - previous_contribution

            for i in self.player_indices:
                if (
                        pending_contributions[i] >= contribution
                        and self.statuses[i]
                ):
                    player_indices.append(i)

            while pots and pots[-1].player_indices == tuple(player_indices):
                amount += pots.pop().amount

            if amount:
                raked_amount, unraked_amount = self.rake(amount, self)
                pot = Pot(raked_amount, unraked_amount, tuple(player_indices))

                pots.append(pot)

            amount = 0
            previous_contribution = contribution

        yield from pots

    def get_effective_ante(self, player_index: int) -> int:
        """Return the effective ante of the player.

        The "effective" ante is effective in that it considers players'
        stacks being too low to post the full ante. In other words, this
        value represents the actual value that the player will ante.

        :param player_index: The player index.
        :return: The effective ante.
        """
        if self.player_count == 2:
            ante = self.antes[not player_index]
        else:
            ante = self.antes[player_index]

        return min(ante, self.starting_stacks[player_index])

    _pots: list[Pot] | None = field(default=None, init=False)
