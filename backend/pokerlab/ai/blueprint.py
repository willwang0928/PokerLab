"""A whole-hand strategy learned offline by self-play, and how to look moves up in it.

This is where the counterfactual regret minimisation studied on Kuhn poker
(:mod:`pokerlab.cfr`) reaches Hold'em. Texas Hold'em is far too large to solve, so a smaller
game that resembles it was solved instead, before the flop to the river:

* **Hands are grouped.** 169 classes before the flop, then 40 groups per street by expected
  strength on the river and by how much that may still change (draws).
* **A few bet sizes.** About half the pot, the pot, and all-in.
* **A few stack depths**, from 5 to 200 big blinds; play uses the nearest.

``research/blueprint/train.c`` learned it with Monte Carlo counterfactual regret minimisation.
Nothing about any particular opponent went into it, and it does not change during play.

**What this is and is not.** In the small game the average strategy approaches an equilibrium.
In real Hold'em that guarantee is gone: hands in one group are played alike, and bets between
the known sizes are translated to one of them. So it is *not* game-theory-optimal Hold'em. Its
claim to strength is what it measures in the Simulation Lab (``docs/opponents.md``).
"""

from __future__ import annotations

import math
import random
import zipfile
from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from itertools import combinations
from pathlib import Path

from ..cards import Card
from ..engine import Street
from ..fasteval import score

PATH = Path(__file__).with_name("blueprint.zip")

FOLD, CALL, RAISE, ALL_IN = range(4)  # CALL is also a check
COARSE, FINE = 15, 6
GROUPS = COARSE * FINE
STREETS = (Street.PREFLOP, Street.FLOP, Street.TURN, Street.RIVER)


@dataclass(frozen=True, slots=True)
class Node:
    street: int
    player: int  # 0: the button
    at: int  # where this decision's probabilities start
    kinds: tuple[int, ...]
    shares: tuple[float, ...]  # raise sizes as shares of the pot after calling
    children: tuple[int, ...]  # a node, -1 a fold, -2 a showdown


@dataclass(frozen=True, slots=True)
class Tree:
    stack: float
    nodes: tuple[Node, ...]
    play: bytes

    def chances(self, node: Node, group: int) -> list[float] | None:
        """How often each action is taken, or ``None`` where self-play never went."""
        n = len(node.kinds)
        at = node.at + group * n
        row = self.play[at : at + n]
        total = sum(row)
        return [x / total for x in row] if total else None


@cache
def stacks() -> tuple[float, ...]:
    with zipfile.ZipFile(PATH) as z:
        return tuple(sorted(float(n[:-5]) for n in z.namelist() if n.endswith(".tree")))


@cache
def tree(stack: float) -> Tree:
    nodes = []
    with zipfile.ZipFile(PATH) as z:
        for line in z.read(f"{stack:g}.tree").decode().splitlines():
            street, player, at, *actions = line.split()
            parts = [a.split(":") for a in actions]
            nodes.append(
                Node(
                    int(street),
                    int(player),
                    int(at),
                    tuple(int(p[0]) for p in parts),
                    tuple(float(p[1]) for p in parts),
                    tuple(int(p[2]) for p in parts),
                )
            )
        return Tree(stack, tuple(nodes), z.read(f"{stack:g}.play"))


def nearest(stack: float) -> Tree:
    """The tree for the closest stack depth, by ratio."""
    return tree(min(stacks(), key=lambda s: abs(math.log(s / max(stack, 0.1)))))


# ------------------------------------------------------------------ hands to groups


@cache
def _cuts() -> list[tuple[list[float], list[list[float]]]]:
    out = []
    with zipfile.ZipFile(PATH) as z:
        for line in z.read("cuts.txt").decode().splitlines():
            x = [float(v) for v in line.split()]
            split = x[COARSE - 1 :]
            out.append(
                (
                    x[: COARSE - 1],
                    [split[i * (FINE - 1) : (i + 1) * (FINE - 1)] for i in range(COARSE)],
                )
            )
    return out


def _suits(cards: Sequence[int]) -> list[int]:
    s = [0, 0, 0, 0]
    for c in cards:
        s[c & 3] |= 1 << (c >> 2)
    return s


@cache
def _flops() -> tuple[dict[tuple[int, ...], int], bytes]:
    index: dict[tuple[int, ...], int] = {}
    for cards in combinations(range(52), 3):
        index.setdefault(tuple(sorted(_suits(cards), reverse=True)), len(index))
    with zipfile.ZipFile(PATH) as z:
        return index, z.read("flop.bin")


def _flop_group(hole: tuple[int, int], board: tuple[int, ...]) -> int:
    index, table = _flops()
    s = _suits(board)
    order = sorted(range(4), key=lambda i: -s[i])  # stable, as in the trainer
    to = {old: new for new, old in enumerate(order)}
    a, b = sorted((c & ~3) | to[c & 3] for c in hole)
    row = index[tuple(s[i] for i in order)]
    return table[row * 1326 + b * (b - 1) // 2 + a]


def strength(hole: tuple[int, int], board: tuple[int, ...]) -> float:
    """Chance that ``hole`` beats a random hand on a full board, ties counting half."""
    mine = score((*hole, *board))
    used = {*hole, *board}
    rest = [c for c in range(52) if c not in used]
    points = 0
    for a, b in combinations(rest, 2):
        x = score((a, b, *board))
        points += 2 if x < mine else (1 if x == mine else 0)
    return points / 1980


@cache
def _late_group(hole: tuple[int, int], board: tuple[int, ...]) -> int:
    if len(board) == 5:
        mean = strength(hole, board)
        square = mean * mean
    else:
        hs = [strength(hole, (*board, c)) for c in range(52) if c not in hole and c not in board]
        mean = sum(hs) / len(hs)
        square = sum(x * x for x in hs) / len(hs)
    coarse, split = _cuts()[len(board) - 3]
    # Cuts are often the exact value of many hands; the margin keeps rounding out of it.
    c = bisect_right(coarse, square + 3e-7)
    return c * FINE + bisect_right(split[c], mean + 3e-7)


def group(hole: Sequence[Card], board: Sequence[Card]) -> int:
    """The group of hands the strategy plays like this one."""
    a, b = hole[0].index, hole[1].index
    if not board:
        x, y = max(a >> 2, b >> 2), min(a >> 2, b >> 2)
        if x == y:
            return x
        return (13 if a & 3 == b & 3 else 91) + x * (x - 1) // 2 + y
    cards = tuple(sorted(c.index for c in board))
    h = (min(a, b), max(a, b))
    return _flop_group(h, cards) if len(cards) == 3 else _late_group(h, cards)


# ------------------------------------------------------------------ following the hand


@dataclass(frozen=True, slots=True)
class Move:
    """A public action: ``amount`` is the total bet on the street for a bet or raise."""

    street: int
    player: int  # 0: the button
    kind: int
    amount: float = 0.0


def _translate(x: float, node: Node, own: bool, u: float) -> int:
    """Which of ``node``'s raises stands for a raise of ``x`` (share of the pot after calling).

    The opponent's sizes between two known ones go to either at random, with the
    pseudo-harmonic chances of Ganzfried and Sandholm (2013), which leave little to gain by
    choosing odd sizes. Our own were chosen from the list, so the nearest is the one."""
    known = [
        (s, i) for i, (k, s) in enumerate(zip(node.kinds, node.shares, strict=True)) if k == RAISE
    ]
    if not known:
        return -1
    if own:
        return min(known, key=lambda k: abs(k[0] - x))[1]
    if x <= known[0][0]:
        return known[0][1]
    for (a, i), (b, j) in zip(known, known[1:], strict=False):
        if x < b:
            return i if u < (b - x) * (1 + a) / ((b - a) * (1 + x)) else j
    return known[-1][1]


def follow(
    t: Tree, moves: Sequence[Move], stack: float, me: int, salt: int = 0, blinds=(0.5, 1.0)
) -> tuple[Node, float] | None:
    """The decision reached after ``moves``, or ``None`` where the small game has ended or has
    no counterpart. Amounts and ``stack`` (the smaller one) are in big blinds.

    The number says how many times larger the last raise was than the one it was taken for."""
    node = t.nodes[0]
    base = 0.0  # what each player put in before this street
    bets = list(blinds)
    street = 0
    larger = 1.0
    for n, m in enumerate(moves):
        if m.street != street:
            base += max(bets)
            bets, street = [0.0, 0.0], m.street
        if node.street != m.street or node.player != m.player:
            return None
        if m.kind in (FOLD, CALL):
            if m.kind not in node.kinds:
                return None
            i = node.kinds.index(m.kind)
            bets[m.player] = max(bets)
            larger = 1.0
        else:
            to = min(m.amount, stack - base)
            facing = max(bets)
            pot = 2 * (base + facing)
            jam = node.kinds.index(ALL_IN) if ALL_IN in node.kinds else -1
            x = (to - facing) / pot
            u = random.Random(f"{salt}:{n}").random()
            i = _translate(x, node, m.player == me, u)
            if base + to >= stack - 1e-9 and jam >= 0:
                i = jam
            elif jam >= 0 and m.player != me and n == len(moves) - 1:
                # Between the largest known raise and all-in: translated the same way, but
                # only to answer it. Once called, the hand goes on, so it was not all-in.
                a = max(
                    (s for k, s in zip(node.kinds, node.shares, strict=True) if k == RAISE),
                    default=0.0,
                )
                b = (stack - base - facing) / pot
                if x > a and (i < 0 or u >= (b - x) * (1 + a) / ((b - a) * (1 + x))):
                    i = jam
            if i < 0:
                i = jam if jam >= 0 else -1
            if i < 0:
                return None
            larger = x / node.shares[i] if i != jam and node.shares[i] else 1.0
            bets[m.player] = to
        nxt = node.children[i]
        if nxt < 0:
            return None
        node = t.nodes[nxt]
    return node, larger
