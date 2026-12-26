"""Exact strategy evaluation: expected value, best response and exploitability.

These are computed over the whole tree, not simulated, so they have no sampling error; on a
tree built with fractions they are exact.

**Best response.** Against a fixed opponent, a player's best decision at an information set
maximises the sum over its nodes of (probability that chance and the opponent lead there) x
(value of the action there). With perfect recall the information sets below never depend on
the choice above, so one bottom-up pass finds a true best response. It must choose one
action per *information set*: choosing per node would let the player see the opponent's card.

**Exploitability.** ``nash_conv`` is what the two players together could gain by switching
to best responses. It is never negative, and zero exactly at a Nash equilibrium.
``exploitability`` is half of it: the average loss per hand, against a perfect opponent and
playing each seat equally often, relative to the value of the game.
"""

from __future__ import annotations

from .tree import CHANCE, TERMINAL, Node, Tree


def expected_value(tree: Tree, profile: list[list]):
    """Player 0's expected payoff per hand."""

    def walk(node: Node):
        if node.player == TERMINAL:
            return node.payoff
        probs = node.probs if node.player == CHANCE else profile[node.infoset]
        total = tree.number(0)
        for p, child in zip(probs, node.children, strict=True):
            if p:
                total += p * walk(child)
        return total

    return walk(tree.root)


def best_response(tree: Tree, profile: list[list], player: int) -> tuple:
    """``(value, choice)``: the most ``player`` can win per hand against the other player's
    part of ``profile``, and an action index per information set of ``player`` that wins it
    (sets the opponent never lets happen get action 0)."""
    value, choice, _ = _respond(tree, profile, player)
    return value, choice


def action_values(tree: Tree, profile: list[list], player: int) -> dict[int, list]:
    """Expected payoff to ``player`` of each action at each of their information sets, given
    that it was reached, against ``profile`` and with best play afterwards. Sets that chance
    and the opponent never lead to are left out."""
    return _respond(tree, profile, player)[2]


def _respond(tree: Tree, profile: list[list], player: int) -> tuple:
    zero = tree.number(0)
    sign = 1 if player == 0 else -1
    reach = [zero] * tree.nodes  # probability that chance and the opponent lead here

    def spread(node: Node, r) -> None:
        reach[node.id] = r
        if node.player == TERMINAL:
            return
        if node.player == player:
            for child in node.children:
                spread(child, r)
            return
        probs = node.probs if node.player == CHANCE else profile[node.infoset]
        for p, child in zip(probs, node.children, strict=True):
            spread(child, r * p)

    spread(tree.root, tree.number(1))
    choice: dict[int, int] = {}
    values: dict[int, list] = {}

    def decide(index: int) -> int:
        if index not in choice:
            info = tree.infosets[index]
            best, best_value = 0, None
            weight = zero
            for node in info.nodes:
                weight += reach[node.id]
            row = []
            for a in range(len(info.actions)):
                total = zero
                for node in info.nodes:
                    if reach[node.id]:
                        total += reach[node.id] * value(node.children[a])
                row.append(total)
                if best_value is None or total > best_value:
                    best, best_value = a, total
            choice[index] = best
            if weight:
                values[index] = [v / weight for v in row]
        return choice[index]

    def value(node: Node):
        if node.player == TERMINAL:
            return sign * node.payoff
        if node.player == player:
            return value(node.children[decide(node.infoset)])
        probs = node.probs if node.player == CHANCE else profile[node.infoset]
        total = zero
        for p, child in zip(probs, node.children, strict=True):
            if p:
                total += p * value(child)
        return total

    best = value(tree.root)
    for info in tree.of(player):
        decide(info.index)
    return best, choice, values


def nash_conv(tree: Tree, profile: list[list]):
    return best_response(tree, profile, 0)[0] + best_response(tree, profile, 1)[0]


def exploitability(tree: Tree, profile: list[list]):
    return nash_conv(tree, profile) / 2


def combine(tree: Tree, first: list[list], second: list[list]) -> list[list]:
    """Player 0's strategy from ``first`` with player 1's from ``second``."""
    return [(first if i.player == 0 else second)[i.index] for i in tree.infosets]


def head_to_head(tree: Tree, a: list[list], b: list[list]):
    """What strategy ``a`` wins per hand from ``b``, each playing both seats equally often."""
    return (
        expected_value(tree, combine(tree, a, b)) - expected_value(tree, combine(tree, b, a))
    ) / 2
