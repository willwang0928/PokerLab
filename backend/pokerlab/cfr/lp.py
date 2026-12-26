"""Exact equilibria by linear programming, sharing no code with the CFR solvers.

A two-player zero-sum game with perfect recall is a linear program of the size of its tree
in *sequence form* (Koller, Megiddo and von Stengel, 1994). A player's variables are
realisation weights ``x(s)``: the product of their own probabilities along a sequence of
their own actions. They satisfy ``x(empty) = 1`` and, at every information set, the
continuations add up to the sequence that leads there. The opponent's best reply is replaced
by its dual, one variable per opponent information set.

The program is solved by the simplex method in **rational arithmetic** (Bland's rule, which
cannot cycle), so the answer is a fraction, not an approximation. Nothing has to be taken on
trust: the two players' programs must give the same value, and the resulting profile must
have exploitability exactly 0 in :mod:`.evaluate`, which is a proof of both.

Fractions are slow. This is meant for small games, as a reference for the CFR solvers.
"""

from __future__ import annotations

from fractions import Fraction

from .tree import CHANCE, TERMINAL, Node, Tree

ZERO, ONE = Fraction(0), Fraction(1)


class Infeasible(ValueError):
    pass


class Unbounded(ValueError):
    pass


def simplex(rows: list[list[Fraction]], rhs: list[Fraction], cost: list[Fraction]):
    """Maximise ``cost . x`` subject to ``rows x = rhs`` and ``x >= 0``: ``(value, x)``."""
    n, m = len(cost), len(rows)
    # Phase 1 starts from one artificial variable per row.
    table = []
    for i, (row, b) in enumerate(zip(rows, rhs, strict=True)):
        s = -1 if b < 0 else 1
        art = [ZERO] * m
        art[i] = ONE
        table.append([s * Fraction(v) for v in row] + art + [s * Fraction(b)])
    basis = [n + i for i in range(m)]

    def pivot(r: int, c: int) -> None:
        p = table[r][c]
        table[r] = [v / p if v else v for v in table[r]]
        base = [(k, v) for k, v in enumerate(table[r]) if v]
        for i, row in enumerate(table):
            f = row[c]
            if i != r and f:
                for k, v in base:
                    row[k] -= f * v
        basis[r] = c

    def optimise(objective: list[Fraction], columns: int) -> None:
        while True:
            # Reduced costs from the basis; Bland: the first improving column.
            priced = [(objective[b], table[i]) for i, b in enumerate(basis) if objective[b]]
            enter = None
            for c in range(columns):
                if objective[c] - sum((v * row[c] for v, row in priced if row[c]), ZERO) > 0:
                    enter = c
                    break
            if enter is None:
                return
            leave = None
            for i, row in enumerate(table):
                if row[enter] > 0:
                    key = (row[-1] / row[enter], basis[i])
                    if leave is None or key < leave[0]:
                        leave = (key, i)
            if leave is None:
                raise Unbounded
            pivot(leave[1], enter)

    optimise([ZERO] * n + [-ONE] * m, n + m)
    if any(b >= n and table[i][-1] for i, b in enumerate(basis)):
        raise Infeasible
    # Artificial variables still in the basis are zero: swap them out, or drop the row
    # (it repeats other rows).
    for i in reversed(range(len(basis))):
        if basis[i] >= n:
            c = next((k for k in range(n) if table[i][k]), None)
            if c is None:
                del table[i], basis[i]
            else:
                pivot(i, c)
    optimise([Fraction(c) for c in cost] + [ZERO] * m, n)
    x = [ZERO] * n
    for i, b in enumerate(basis):
        x[b] = table[i][-1]
    return sum((c * v for c, v in zip(cost, x, strict=True)), ZERO), x


class SequenceForm:
    """The program of one player: maximise the payoff guaranteed against any opponent."""

    def __init__(self, tree: Tree, player: int):
        if tree.number is not Fraction:
            raise ValueError("the exact solver needs a tree built with fractions")
        self.tree, self.player = tree, player
        other = 1 - player
        self.own = [None] + [(i.index, a) for i in tree.of(player) for a in range(len(i.actions))]
        theirs = [None] + [(i.index, a) for i in tree.of(other) for a in range(len(i.actions))]
        self.col = {s: k for k, s in enumerate(self.own)}
        their_sets = [None] + [i.index for i in tree.of(other)]
        nx, nq, ns = len(self.own), len(their_sets), len(theirs)
        q = {s: nx + 2 * k for k, s in enumerate(their_sets)}  # free: q = plus - minus
        self.n = nx + 2 * nq + ns

        gain: dict = {}  # (own sequence, their sequence) -> chance-weighted payoff
        sign = 1 if player == 0 else -1

        def collect(node: Node, p: Fraction, last: tuple) -> None:
            if node.player == TERMINAL:
                key = (last[player], last[other])
                gain[key] = gain.get(key, ZERO) + sign * p * node.payoff
            for k, child in enumerate(node.children):
                if node.player == CHANCE:
                    collect(child, p * node.probs[k], last)
                else:
                    here = (node.infoset, k)
                    collect(child, p, (here, last[1]) if node.player == 0 else (last[0], here))

        collect(tree.root, ONE, (None, None))

        self.rows: list[list[Fraction]] = []
        self.rhs: list[Fraction] = []
        row = [ZERO] * self.n
        row[0] = ONE
        self._add(row, ONE)
        for info in tree.of(player):
            row = [ZERO] * self.n
            for a in range(len(info.actions)):
                row[self.col[(info.index, a)]] = ONE
            row[self.col[info.parent]] -= ONE
            self._add(row, ZERO)
        # Each opponent sequence: value of its set <= payoff there + values of the sets below.
        for k, seq in enumerate(theirs):
            row = [ZERO] * self.n

            def value(which, amount, row=row):
                row[q[which]] += amount
                row[q[which] + 1] -= amount

            value(None if seq is None else seq[0], ONE)
            for info in tree.of(other):
                if info.parent == seq:
                    value(info.index, -ONE)
            for s in self.own:
                row[self.col[s]] -= gain.get((s, seq), ZERO)
            row[nx + 2 * nq + k] = ONE
            self._add(row, ZERO)
        self.objective = [ZERO] * self.n
        self.objective[q[None]], self.objective[q[None] + 1] = ONE, -ONE

    def _add(self, row, b) -> None:
        self.rows.append(row)
        self.rhs.append(b)

    def solve(self) -> tuple[Fraction, dict]:
        """``(guaranteed payoff, weights)`` with a weight for every own sequence."""
        value, x = simplex(self.rows, self.rhs, self.objective)
        return value, {s: x[k] for s, k in self.col.items()}

    def weight_range(self, value: Fraction, seq: tuple[int, int]) -> tuple[Fraction, Fraction]:
        """The smallest and largest weight of one sequence over **all** optimal strategies."""
        rows, rhs = [*self.rows, self.objective], [*self.rhs, value]
        cost = [ZERO] * self.n
        cost[self.col[seq]] = ONE
        high = simplex(rows, rhs, cost)[0]
        low = -simplex(rows, rhs, [-c for c in cost])[0]
        return low, high


def behaviour(tree: Tree, weights: dict) -> dict[int, list[Fraction]]:
    """Action probabilities from realisation weights. A set the player's own strategy never
    reaches gets equal probabilities: they affect neither payoffs nor exploitability."""
    out = {}
    for info in tree.infosets:
        if (info.index, 0) not in weights:
            continue
        total = weights[info.parent]
        n = len(info.actions)
        out[info.index] = [
            weights[(info.index, a)] / total if total else Fraction(1, n) for a in range(n)
        ]
    return out


def solve(tree: Tree) -> tuple[Fraction, list[list[Fraction]]]:
    """The exact value of the game to player 0, and an exact equilibrium profile."""
    first, x = SequenceForm(tree, 0).solve()
    second, y = SequenceForm(tree, 1).solve()
    if first != -second:
        raise ArithmeticError(f"the two programs disagree: {first} and {-second}")
    probs = behaviour(tree, x) | behaviour(tree, y)
    return first, [probs[i.index] for i in tree.infosets]
