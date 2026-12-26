"""Two-player zero-sum games in extensive form, as an explicit tree.

A game is described by a small object (see :class:`Game`); :func:`build` expands it once
into nodes and information sets, which every algorithm here works on. Payoffs are to
player 0; player 1 receives the negative.

**Numbers.** ``build(game)`` uses :class:`~fractions.Fraction`, so evaluation is exact.
``build(game, float)`` uses floats, for the iterative solvers.

**Perfect recall** (no player forgets what they knew or did) is what makes behaviour
strategies sufficient and CFR's guarantee valid, so it is checked, not assumed: every node
of an information set must follow the same last information set and action of its player.
"""

from __future__ import annotations

from collections.abc import Callable, Hashable, Sequence
from fractions import Fraction
from typing import Any, Protocol

CHANCE = -1
TERMINAL = -2


class Game(Protocol):
    """States are opaque. ``player`` returns 0, 1, ``CHANCE`` or ``TERMINAL``."""

    def root(self) -> Any: ...
    def player(self, state: Any) -> int: ...
    def chance(self, state: Any) -> Sequence[tuple[Any, Fraction]]: ...
    def actions(self, state: Any) -> Sequence[str]: ...
    def next(self, state: Any, action: str) -> Any: ...
    def payoff(self, state: Any) -> Fraction | int: ...
    def infoset(self, state: Any) -> Hashable: ...


class Node:
    __slots__ = ("id", "player", "infoset", "children", "probs", "payoff")

    def __init__(self, id: int, player: int):
        self.id = id
        self.player = player
        self.infoset = -1  # decision nodes: index into Tree.infosets
        self.children: list[Node] = []
        self.probs: list = []  # chance nodes
        self.payoff: Any = 0  # terminal nodes, to player 0


class InfoSet:
    __slots__ = ("index", "key", "player", "actions", "nodes", "parent")

    def __init__(self, index: int, key, player: int, actions: tuple[str, ...], parent):
        self.index = index
        self.key = key
        self.player = player
        self.actions = actions
        self.nodes: list[Node] = []
        # This player's previous (information set index, action index), or None.
        self.parent: tuple[int, int] | None = parent


class Tree:
    def __init__(self, root: Node, infosets: list[InfoSet], nodes: int, number: Callable):
        self.root = root
        self.infosets = infosets
        self.nodes = nodes
        self.number = number
        self.by_key = {i.key: i for i in infosets}

    def of(self, player: int) -> list[InfoSet]:
        return [i for i in self.infosets if i.player == player]

    def payoff_range(self):
        """Largest minus smallest payoff (Delta in the regret bound)."""
        seen: list = []
        stack = [self.root]
        while stack:
            n = stack.pop()
            if n.player == TERMINAL:
                seen.append(n.payoff)
            stack.extend(n.children)
        return max(seen) - min(seen)

    def uniform(self) -> list[list]:
        """The profile that plays every action equally often."""
        one = self.number(1)
        return [[one / len(i.actions)] * len(i.actions) for i in self.infosets]

    def profile(self, table: dict) -> list[list]:
        """A profile from ``{infoset key: {action: probability}}``; missing actions are 0."""
        out = []
        for i in self.infosets:
            row = table[i.key]
            if set(row) - set(i.actions):
                raise ValueError(f"unknown action at {i.key!r}: {sorted(row)}")
            out.append([self.number(row.get(a, 0)) for a in i.actions])
        check_profile(self, out)
        return out


def check_profile(tree: Tree, profile: list[list], tol: float = 1e-9) -> None:
    if len(profile) != len(tree.infosets):
        raise ValueError("one distribution per information set is needed")
    for i, p in zip(tree.infosets, profile, strict=True):
        if len(p) != len(i.actions) or min(p) < 0 or abs(sum(p) - 1) > tol:
            raise ValueError(f"not a probability distribution at {i.key!r}: {p}")


def build(game: Game, number: Callable = Fraction) -> Tree:
    infosets: list[InfoSet] = []
    index: dict = {}
    count = 0

    def expand(state, last: tuple) -> Node:
        nonlocal count
        player = game.player(state)
        node = Node(count, player)
        count += 1
        if player == TERMINAL:
            node.payoff = number(game.payoff(state))
        elif player == CHANCE:
            outcomes = game.chance(state)
            if sum(Fraction(p) for _, p in outcomes) != 1 or min(p for _, p in outcomes) <= 0:
                raise ValueError("chance probabilities must be positive and add up to 1")
            for nxt, p in outcomes:
                node.probs.append(number(p))
                node.children.append(expand(nxt, last))
        else:
            key, actions = game.infoset(state), tuple(game.actions(state))
            if key not in index:
                index[key] = len(infosets)
                infosets.append(InfoSet(index[key], key, player, actions, last[player]))
            info = infosets[index[key]]
            if info.player != player or info.actions != actions:
                raise ValueError(f"nodes of {key!r} differ in player or actions")
            if info.parent != last[player]:
                raise ValueError(f"no perfect recall at {key!r}")
            node.infoset = info.index
            info.nodes.append(node)
            for k, a in enumerate(actions):
                here = (info.index, k)
                seen = (here, last[1]) if player == 0 else (last[0], here)
                node.children.append(expand(game.next(state, a), seen))
        return node

    root = expand(game.root(), (None, None))
    return Tree(root, infosets, count, number)
