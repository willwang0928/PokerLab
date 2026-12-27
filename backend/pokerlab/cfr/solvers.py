"""Counterfactual regret minimisation, exact and sampled.

**Idea.** At each information set *I*, the *counterfactual regret* of action *a* is how much
more the player would have won by always playing *a* there, weighted by the probability that
chance and the opponent (not the player) lead there. Regret matching plays each action in
proportion to its positive accumulated regret. The players' total regret is at most the sum
of these local regrets, which grow like sqrt(T); in a zero-sum game the **average** strategy
is therefore within O(1/sqrt(T)) of equilibrium (Zinkevich et al., 2007). The current
strategy has no such guarantee.

============  ======================================================================
``cfr``       both players updated at once from the same strategies; uniform average
``cfr-alt``   the same, but players take turns, each answering the other's newest play
``cfr+``      taking turns, negative totals cut to zero, average weighted by iteration
              (Tammelin, 2014)
``external``  Monte Carlo CFR (Lanctot et al., 2009): chance and the opponent are
              sampled, all of the player's own actions are tried
``outcome``   Monte Carlo CFR following one sampled hand per update, exploring with
              probability ``epsilon``
============  ======================================================================

``touched`` counts visited tree nodes, a cost measure that does not depend on the machine.

**Reproducible.** The deterministic solvers have no randomness, the sampled ones only
``random.Random(seed).random()``, whose sequence is the same in every Python version. Floats
are added in plain loops: the built-in ``sum`` rounds differently since Python 3.12.
"""

from __future__ import annotations

import random

from .tree import CHANCE, TERMINAL, Node, Tree


def regret_matching(regrets: list[float]) -> list[float]:
    """Probabilities in proportion to positive regret; equal if there is none."""
    total = 0.0
    for r in regrets:
        if r > 0.0:
            total += r
    if total > 0.0:
        return [r / total if r > 0.0 else 0.0 for r in regrets]
    return [1.0 / len(regrets)] * len(regrets)


class Solver:
    def __init__(self, tree: Tree, initial_regrets: list[list[float]] | None = None):
        if tree.number is not float:
            raise ValueError("the iterative solvers need a tree built with floats")
        self.tree = tree
        self.t = 0
        self.touched = 0
        self.regrets = (
            [list(r) for r in initial_regrets]
            if initial_regrets
            else [[0.0] * len(i.actions) for i in tree.infosets]
        )
        self.sums = [[0.0] * len(i.actions) for i in tree.infosets]

    def step(self) -> None:
        raise NotImplementedError

    def run(self, iterations: int) -> Solver:
        for _ in range(iterations):
            self.step()
        return self

    def state(self) -> dict:
        """Everything that changes while it runs, as JSON values (floats keep every bit)."""
        return {
            "t": self.t,
            "touched": self.touched,
            "regrets": [list(r) for r in self.regrets],
            "sums": [list(r) for r in self.sums],
        }

    def restore(self, state: dict) -> None:
        """Continue from a :meth:`state` of the same solver on the same tree."""
        shape = [len(i.actions) for i in self.tree.infosets]
        regrets = [[float(x) for x in r] for r in state["regrets"]]
        sums = [[float(x) for x in r] for r in state["sums"]]
        if [len(r) for r in regrets] != shape or [len(r) for r in sums] != shape:
            raise ValueError("this state belongs to another game")
        self.regrets, self.sums = regrets, sums
        self.t, self.touched = int(state["t"]), int(state["touched"])

    def current(self) -> list[list[float]]:
        return [regret_matching(r) for r in self.regrets]

    def average(self) -> list[list[float]]:
        """The average strategy, the one with the convergence guarantee (equal
        probabilities where nothing was accumulated)."""
        out = []
        for row in self.sums:
            total = 0.0
            for v in row:
                total += v
            out.append([v / total for v in row] if total > 0.0 else [1.0 / len(row)] * len(row))
        return out


class FullCFR(Solver):
    """CFR over the whole tree: ``cfr``, ``cfr-alt`` and ``cfr+``."""

    def __init__(self, tree, initial_regrets=None, *, alternating=False, plus=False, linear=False):
        super().__init__(tree, initial_regrets)
        self.alternating, self.plus, self.linear = alternating, plus, linear

    def step(self) -> None:
        self.t += 1
        weight = float(self.t) if self.linear else 1.0
        for updating in ((0,), (1,)) if self.alternating else ((0, 1),):
            # One strategy for the whole pass, and regrets applied only after it: an
            # information set has several nodes, which must all see the same strategy.
            sigma = self.current()
            change = [[0.0] * len(r) for r in self.regrets]
            sums = self.sums

            def walk(node: Node, reach0: float, reach1: float, chance: float) -> float:
                self.touched += 1
                if node.player == TERMINAL:
                    return node.payoff
                total = 0.0
                if node.player == CHANCE:
                    for p, child in zip(node.probs, node.children, strict=True):  # noqa: B023
                        total += p * walk(child, reach0, reach1, chance * p)  # noqa: B023
                    return total
                probs = sigma[node.infoset]  # noqa: B023
                values = []
                for p, child in zip(probs, node.children, strict=True):
                    if node.player == 0:
                        v = walk(child, reach0 * p, reach1, chance)  # noqa: B023
                    else:
                        v = walk(child, reach0, reach1 * p, chance)  # noqa: B023
                    values.append(v)
                    total += p * v
                if node.player in updating:  # noqa: B023
                    if node.player == 0:
                        mine, others, sign = reach0, reach1 * chance, 1.0
                    else:
                        mine, others, sign = reach1, reach0 * chance, -1.0
                    d, s = change[node.infoset], sums[node.infoset]  # noqa: B023
                    # Counted once per node, with the chance probability, so that the
                    # weights within one information set add up to the player's own reach.
                    for a, v in enumerate(values):
                        d[a] += others * sign * (v - total)
                        s[a] += weight * chance * mine * probs[a]
                return total

            walk(self.tree.root, 1.0, 1.0, 1.0)
            for row, d in zip(self.regrets, change, strict=True):
                for a, v in enumerate(d):
                    r = row[a] + v
                    row[a] = r if r > 0.0 or not self.plus else 0.0


class SampledSolver(Solver):
    def __init__(self, tree, initial_regrets=None, *, seed: int = 0):
        super().__init__(tree, initial_regrets)
        self._rng = random.Random(seed)
        self.random = self._rng.random

    def state(self) -> dict:
        version, numbers, gauss = self._rng.getstate()
        return {**super().state(), "rng": [version, list(numbers), gauss]}

    def restore(self, state: dict) -> None:
        version, numbers, gauss = state["rng"]
        self._rng.setstate((version, tuple(numbers), gauss))
        super().restore(state)

    def pick(self, probs: list[float]) -> int:
        """Sample an index (tests replace this to enumerate every outcome)."""
        x, last = self.random(), 0
        for k, p in enumerate(probs):
            if p > 0.0:
                last = k
                if x < p:
                    return k
                x -= p
        return last  # rounding: the probabilities added up to a little under 1


class ExternalSampling(SampledSolver):
    def step(self) -> None:
        self.t += 1
        for player in (0, 1):
            self._walk(self.tree.root, player, {})

    def _walk(self, node: Node, player: int, sampled: dict[int, int]) -> float:
        """A sampled value of the node to ``player``."""
        self.touched += 1
        if node.player == TERMINAL:
            return node.payoff if player == 0 else -node.payoff
        if node.player == CHANCE:
            return self._walk(node.children[self.pick(node.probs)], player, sampled)
        i = node.infoset
        probs = regret_matching(self.regrets[i])
        if node.player != player:
            # One choice per information set, even if several of its nodes are visited.
            if i not in sampled:
                sampled[i] = self.pick(probs)
                # Visited in proportion to the opponent's own reach: an unbiased average.
                row = self.sums[i]
                for a, p in enumerate(probs):
                    row[a] += p
            return self._walk(node.children[sampled[i]], player, sampled)
        values, total = [], 0.0
        for p, child in zip(probs, node.children, strict=True):
            v = self._walk(child, player, sampled)
            values.append(v)
            total += p * v
        row = self.regrets[i]
        for a, v in enumerate(values):
            row[a] += v - total
        return total


class OutcomeSampling(SampledSolver):
    def __init__(self, tree, initial_regrets=None, *, seed: int = 0, epsilon: float = 0.6):
        super().__init__(tree, initial_regrets, seed=seed)
        if not 0.0 < epsilon <= 1.0:
            raise ValueError("epsilon must be in (0, 1]: every hand needs a chance")
        self.epsilon = epsilon

    def step(self) -> None:
        self.t += 1
        for player in (0, 1):
            self._hand(player)

    def _hand(self, player: int) -> None:
        node = self.tree.root
        path = []  # the player's decisions: (infoset, action, probs, own, others, sampling)
        own = others = sampling = 1.0  # reach of the player, of chance + opponent, of the sampler
        while node.player != TERMINAL:
            self.touched += 1
            if node.player == CHANCE:
                a = self.pick(node.probs)
                others *= node.probs[a]
                sampling *= node.probs[a]
            else:
                probs = regret_matching(self.regrets[node.infoset])
                if node.player == player:
                    n = len(probs)
                    mix = [self.epsilon / n + (1.0 - self.epsilon) * p for p in probs]
                    a = self.pick(mix)
                    path.append((node.infoset, a, probs, own, others, sampling))
                    own *= probs[a]
                    sampling *= mix[a]
                else:
                    a = self.pick(probs)
                    others *= probs[a]
                    sampling *= probs[a]
            node = node.children[a]
        self.touched += 1
        payoff = node.payoff if player == 0 else -node.payoff
        # Backwards: tail = probability that the player continues to this ending from there.
        tail = 1.0
        others_after = others
        for infoset, a, probs, own_here, _, sampled_here in reversed(path):
            # payoff / P(sampling this hand) x P(chance and the opponent play this hand)
            w = payoff * others_after / sampling
            here = tail * probs[a]
            regrets, sums = self.regrets[infoset], self.sums[infoset]
            for b, p in enumerate(probs):
                regrets[b] += w * ((tail if b == a else 0.0) - here)
                sums[b] += own_here / sampled_here * p
            tail = here


def make(name: str, tree: Tree, *, seed: int = 0, initial_regrets=None) -> Solver:
    if name == "cfr":
        return FullCFR(tree, initial_regrets)
    if name == "cfr-alt":
        return FullCFR(tree, initial_regrets, alternating=True)
    if name == "cfr+":
        return FullCFR(tree, initial_regrets, alternating=True, plus=True, linear=True)
    if name == "external":
        return ExternalSampling(tree, initial_regrets, seed=seed)
    if name == "outcome":
        return OutcomeSampling(tree, initial_regrets, seed=seed)
    raise ValueError(f"unknown algorithm {name!r} (choose from {', '.join(ALGORITHMS)})")


ALGORITHMS = ("cfr", "cfr-alt", "cfr+", "external", "outcome")
