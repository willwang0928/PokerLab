"""Kuhn poker agents: fixed policies, the exact equilibrium, and trained strategies.

**Hidden information.** An agent is a table of betting probabilities by *information set*,
and :meth:`Agent.act` receives only the name of one: the agent's own card and the betting so
far (``Q:pb``). There is no parameter through which the other card could reach it.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
from typing import Any

from . import evaluate
from .kuhn import Kuhn, equilibrium, equilibrium_distance
from .solvers import make
from .tree import Tree, build


@lru_cache(maxsize=1)
def tree() -> Tree:
    """The three-card game, shared (it is never modified)."""
    return build(Kuhn(3), float)


@dataclass(frozen=True)
class Agent:
    ref: str
    label: str
    note: str
    bet: Mapping[str, float]  # information set -> probability of betting or calling

    def act(self, infoset: str, u: float) -> str:
        """``b`` (bet or call) or ``p`` (check or fold), for a uniform random ``u``."""
        return "b" if u < self.bet[infoset] else "p"

    def profile(self) -> list[list[float]]:
        return [[1.0 - self.bet[i.key], self.bet[i.key]] for i in tree().infosets]

    def view(self) -> dict[str, Any]:
        t, p = tree(), self.profile()
        return {
            "ref": self.ref,
            "label": self.label,
            "note": self.note,
            "bet": dict(self.bet),
            "exploitability": evaluate.exploitability(t, p),
            "value": evaluate.expected_value(t, p),  # to the first player, against itself
            "distance": equilibrium_distance(t, p)[0],
        }


def bets_of(profile: list[list[float]]) -> dict[str, float]:
    return {i.key: float(p[1]) for i, p in zip(tree().infosets, profile, strict=True)}


def _fixed(ref: str, label: str, note: str, by_card: tuple[float, float, float]) -> Agent:
    bet = {i.key: by_card["JQK".index(i.key[0])] for i in tree().infosets}
    return Agent(ref, label, note, bet)


@lru_cache(maxsize=1)
def presets() -> dict[str, Agent]:
    """Agents that are always available. The trained ones are computed on first use (well
    under a second); training is deterministic, so they never change."""

    def trained(name: str, iterations: int, label: str) -> Agent:
        solver = make(name, tree(), seed=1).run(iterations)
        note = f"{name}, {iterations:,} training iterations"
        return Agent(f"preset:{name}-{iterations}", label, note, bets_of(solver.average()))

    # One member of the family of equilibria, with some bluffing (see .kuhn).
    exact = {k: float(v["b"]) for k, v in equilibrium(Fraction(1, 6)).items()}
    agents = [
        _fixed("fixed:random", "Random", "Bets or passes with equal chance", (0.5, 0.5, 0.5)),
        _fixed("fixed:maniac", "Always bets", "Bets and calls with every card", (1.0, 1.0, 1.0)),
        _fixed("fixed:passive", "Never bets", "Checks and folds every card", (0.0, 0.0, 0.0)),
        _fixed("fixed:rock", "King only", "Bets and calls only with the king", (0.0, 0.0, 1.0)),
        trained("cfr", 10, "Beginner CFR"),
        trained("external", 1_000, "Sampled CFR"),
        trained("cfr+", 1_000, "CFR+"),
        Agent("exact", "Exact equilibrium", "The known solution, not trained", exact),
    ]
    return {a.ref: a for a in agents}


def action_values(profile: list[list[float]], player: int) -> dict[str, tuple[float, float]]:
    """``player``'s expected result of the hand, in antes, for passing and betting at each
    information set, against ``profile`` and playing on as well as possible afterwards.

    Computed from the opponent's *strategy* and the odds of each card given the betting, not
    from the card they hold. Sets the opponent's play never reaches are left out."""
    return {
        tree().infosets[i].key: (v[0], v[1])
        for i, v in evaluate.action_values(tree(), profile, player).items()
    }


@lru_cache(maxsize=1)
def equilibrium_bets() -> dict[str, tuple[float, float]]:
    """The lowest and highest betting probability over all equilibria. Every probability is
    linear in the bluffing frequency alpha, so the ends of its range give the extremes."""
    low, high = equilibrium(0), equilibrium(Fraction(1, 3))
    return {k: (float(low[k]["b"]), float(high[k]["b"])) for k in low}


def compare(agents: list[Agent]) -> dict[str, Any]:
    """Exact winnings per hand of each agent (row) against each other (column), playing each
    seat equally often."""
    t, profiles = tree(), [a.profile() for a in agents]
    return {
        "agents": [a.view() for a in agents],
        "matrix": [[evaluate.head_to_head(t, a, b) for b in profiles] for a in profiles],
        "equilibrium": {k: list(v) for k, v in equilibrium_bets().items()},
    }


def table() -> str:
    """The built-in agents and their exact results against each other, as Markdown."""
    c = compare(list(presets().values()))
    names = [a["label"] for a in c["agents"]]
    lines = [
        "| Agent | Exploitability | " + " | ".join(f"vs {n}" for n in names) + " |",
        "|---" * (len(names) + 2) + "|",
    ]
    for a, row in zip(c["agents"], c["matrix"], strict=True):
        cells = [f"{v + 0.0:+.3f}" if abs(v) >= 0.0005 else "0" for v in row]
        lines.append(f"| {a['label']} | {a['exploitability']:.5f} | " + " | ".join(cells) + " |")
    return "\n".join(lines)
