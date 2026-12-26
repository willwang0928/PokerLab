"""Kuhn poker (H. W. Kuhn, 1950), with a deck of ``cards`` >= 3 different ranks.

Each player antes 1 and gets one card. Player 1 passes or bets 1; the other may then pass
or bet (after a pass), or fold (pass) or call (bet) after a bet. The higher card wins at a
showdown. ``p`` is pass/check/fold, ``b`` is bet/call.

    pp   showdown for 1      bp   player 1 wins 1      bb   showdown for 2
    pbp  player 2 wins 1     pbb  showdown for 2

In code the players are 0 and 1; in text they are player 1 (first to act) and player 2.
An information set is named by the player's card and the betting so far, such as ``Q:pb``.

**Known solution for three cards.** Player 1 has a one-parameter family of equilibrium
strategies, ``0 <= alpha <= 1/3``; player 2 has exactly one; the value to player 1 is
-1/18. :mod:`.lp` proves these statements by exact arithmetic instead of quoting them.
"""

from __future__ import annotations

from fractions import Fraction
from itertools import permutations

from .tree import CHANCE, TERMINAL, Tree

F = Fraction
VALUE = F(-1, 18)  # of the three-card game, to player 1
_DONE = {"pp", "bp", "bb", "pbp", "pbb"}


class Kuhn:
    def __init__(self, cards: int = 3):
        if cards < 3:
            raise ValueError("Kuhn poker needs at least three cards")
        self.cards = cards
        self.names = "JQK" if cards == 3 else [str(i + 1) for i in range(cards)]

    def root(self):
        return None

    def player(self, state) -> int:
        if state is None:
            return CHANCE
        history = state[1]
        return TERMINAL if history in _DONE else len(history) % 2

    def chance(self, state):
        deals = list(permutations(range(self.cards), 2))
        return [((d, ""), F(1, len(deals))) for d in deals]

    def actions(self, state):
        return ("p", "b")

    def next(self, state, action):
        return (state[0], state[1] + action)

    def payoff(self, state) -> int:
        (mine, theirs), history = state
        if history == "bp":
            return 1
        if history == "pbp":
            return -1
        stake = 1 if history == "pp" else 2
        return stake if mine > theirs else -stake

    def infoset(self, state):
        (first, second), history = state
        return f"{self.names[first if len(history) % 2 == 0 else second]}:{history}"


def equilibrium(alpha: Fraction | int = 0) -> dict:
    """The three-card equilibrium with player 1 bluffing the jack with probability alpha."""

    def bet(p):
        return {"p": 1 - p, "b": p}

    a, third = F(alpha), F(1, 3)
    return {
        "J:": bet(a), "Q:": bet(F(0)), "K:": bet(3 * a),
        "J:pb": bet(F(0)), "Q:pb": bet(a + third), "K:pb": bet(F(1)),
        "J:b": bet(F(0)), "Q:b": bet(third), "K:b": bet(F(1)),
        "J:p": bet(third), "Q:p": bet(F(0)), "K:p": bet(F(1)),
    }  # fmt: skip


def equilibrium_distance(tree: Tree, profile: list[list]) -> tuple[float, float]:
    """``(distance, alpha)``: the largest difference in any betting probability between a
    three-card profile and the nearest member of the equilibrium family, and that member.

    Every probability in the family is linear in alpha, so the distance is convex in alpha
    and a ternary search over [0, 1/3] finds the minimum."""
    bets = {i.key: float(p[1]) for i, p in zip(tree.infosets, profile, strict=True)}
    fixed = {k: float(v["b"]) for k, v in equilibrium(0).items()}
    slope = {"J:": 1.0, "K:": 3.0, "Q:pb": 1.0}

    def dist(a: float) -> float:
        return max(abs(bets[k] - fixed[k] - slope.get(k, 0.0) * a) for k in bets)

    lo, hi = 0.0, 1 / 3
    for _ in range(100):
        m1, m2 = lo + (hi - lo) / 3, hi - (hi - lo) / 3
        if dist(m1) <= dist(m2):
            hi = m2
        else:
            lo = m1
    a = (lo + hi) / 2
    return dist(a), a
