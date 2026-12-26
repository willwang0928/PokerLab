"""The experiments behind ``docs/cfr/results.md``: ``python -m pokerlab.cfr``.

1. The exact solution by linear programming, and the range of every equilibrium
   probability, for the three-card game; exact values for larger decks.
2. Convergence of each algorithm: exact exploitability of the average strategy at
   checkpoints. Sampled algorithms are repeated with several seeds.
3. What the trained strategies win from simple opponents, computed exactly.

The output depends only on the code and the settings below (no clock, no machine details),
so a rerun must reproduce the committed files byte for byte.
"""

from __future__ import annotations

import json
import math
from fractions import Fraction
from pathlib import Path
from typing import Any

from . import evaluate, lp
from .kuhn import Kuhn, equilibrium, equilibrium_distance
from .solvers import ALGORITHMS, make
from .tree import Tree, build

DETERMINISTIC = ("cfr", "cfr-alt", "cfr+")
CHECKPOINTS = {name: (10, 100, 1_000, 10_000) for name in DETERMINISTIC} | {
    name: (100, 1_000, 10_000, 100_000) for name in ("external", "outcome")
}
SEEDS = 10
DECKS = (3, 4, 5, 6)


def slope(xs: list[float], ys: list[float]) -> float:
    """Least-squares slope of log(y) on log(x): -0.5 means error like 1/sqrt(x)."""
    lx, ly = [math.log(x) for x in xs], [math.log(y) for y in ys]
    mx, my = math.fsum(lx) / len(lx), math.fsum(ly) / len(ly)
    top = math.fsum((a - mx) * (b - my) for a, b in zip(lx, ly, strict=True))
    return top / math.fsum((a - mx) ** 2 for a in lx)


def exact() -> dict[str, Any]:
    tree = build(Kuhn(3))
    value, profile = lp.solve(tree)
    ranges = {}
    for player in (0, 1):
        form = lp.SequenceForm(tree, player)
        best, _ = form.solve()
        # First decisions only: there a realisation weight is the probability itself.
        for info in tree.of(player):
            if info.parent is None:
                low, high = form.weight_range(best, (info.index, 1))
                ranges[info.key] = [str(low), str(high)]
    decks = []
    for n in DECKS:
        t = build(Kuhn(n))
        v, p = lp.solve(t)
        decks.append(
            {
                "cards": n,
                "nodes": t.nodes,
                "infosets": len(t.infosets),
                "value": str(v),
                "exploitability": str(evaluate.exploitability(t, p)),
            }
        )
    return {
        "value": str(value),
        "exploitability": str(evaluate.exploitability(tree, profile)),
        "bet_probability_ranges": ranges,
        "decks": decks,
    }


def _median(xs: list[float]) -> float:
    s = sorted(xs)
    m = len(s) // 2
    return s[m] if len(s) % 2 else (s[m - 1] + s[m]) / 2


def converge(tree: Tree, name: str, checkpoints: tuple[int, ...], seeds: int) -> dict[str, Any]:
    runs, final = [], []
    for seed in range(1 if name in DETERMINISTIC else seeds):
        solver = make(name, tree, seed=seed)
        run = []
        for t in checkpoints:
            solver.run(t - solver.t)
            run.append((solver.touched, evaluate.exploitability(tree, solver.average())))
        runs.append(run)
        final.append(solver.average())
    rows = []
    for k, t in enumerate(checkpoints):
        errors = [r[k][1] for r in runs]
        rows.append(
            {
                "iterations": t,
                "nodes_touched": round(_median([r[k][0] for r in runs])),
                "exploitability": float(f"{_median(errors):.4g}"),
                "min": float(f"{min(errors):.4g}"),
                "max": float(f"{max(errors):.4g}"),
            }
        )
    fit = slope([r["iterations"] for r in rows], [r["exploitability"] for r in rows])
    first = final[0]
    distance, alpha = equilibrium_distance(tree, first)
    return {
        "algorithm": name,
        "runs": len(runs),
        "checkpoints": rows,
        "slope": round(fit, 2),
        "value": float(f"{evaluate.expected_value(tree, first):.6f}"),
        "distance_to_equilibrium": float(f"{distance:.3g}"),
        "alpha": float(f"{alpha:.3g}"),
        "_profile": first,
    }


def opponents(tree: Tree) -> dict[str, list[list]]:
    """Simple opponents: they use their card and the betting, never the other card."""

    def by(f) -> list[list]:
        out = []
        for i in tree.infosets:
            card, history = i.key.split(":")
            b = f("JQK".index(card), history)
            out.append([tree.number(1 - b), tree.number(b)])
        return out

    half = Fraction(1, 2)
    return {
        "uniform random": tree.uniform(),
        "always bets and calls": by(lambda c, h: Fraction(1)),
        "never bets or calls": by(lambda c, h: Fraction(0)),
        "bets and calls with K only": by(lambda c, h: Fraction(int(c == 2))),
        "K always, Q half the time": by(lambda c, h: (Fraction(0), half, Fraction(1))[c]),
    }


def run(checkpoints: dict[str, tuple[int, ...]] | None = None, seeds: int = SEEDS) -> dict:
    checkpoints = checkpoints or CHECKPOINTS
    tree = build(Kuhn(3), float)
    results = [converge(tree, a, checkpoints[a], seeds) for a in ALGORITHMS]
    trained = {r["algorithm"]: r.pop("_profile") for r in results}
    nash = tree.profile(equilibrium(0))
    matches = []
    for name, opp in opponents(tree).items():
        row: dict[str, Any] = {
            "opponent": name,
            "exploitability": float(f"{evaluate.exploitability(tree, opp):.4f}"),
            "exact equilibrium": float(f"{evaluate.head_to_head(tree, nash, opp):.4f}"),
        }
        for a in ("cfr+", "external"):
            # (+ 0.0 turns a rounded -0.0 into 0.0)
            row[a] = float(f"{evaluate.head_to_head(tree, trained[a], opp):.4f}") + 0.0
        matches.append(row)
    return {"seeds": seeds, "exact": exact(), "convergence": results, "matches": matches}


def markdown(r: dict[str, Any]) -> str:
    e = r["exact"]
    out = [
        "# Kuhn poker: results",
        "",
        "Generated by `python -m pokerlab.cfr`; method and limits in [`../cfr.md`](../cfr.md).",
        "Payoffs are in antes per hand.",
        "",
        "## Exact solution (rational arithmetic)",
        "",
        f"Value to player 1: **{e['value']}**. Exploitability of the solution: "
        f"**{e['exploitability']}**.",
        "",
        "Betting probability at each first decision, over *all* equilibria:",
        "",
        "| Information set | Lowest | Highest |",
        "|---|---|---|",
    ]
    out += [f"| `{k}` | {lo} | {hi} |" for k, (lo, hi) in e["bet_probability_ranges"].items()]
    out += [
        "",
        "| Cards | Tree nodes | Information sets | Value to player 1 | Exploitability |",
        "|---|---|---|---|---|",
    ]
    out += [
        f"| {d['cards']} | {d['nodes']} | {d['infosets']} | {d['value']} | {d['exploitability']} |"
        for d in e["decks"]
    ]
    out += [
        "",
        "## Convergence",
        "",
        f"Exploitability of the average strategy. Sampled algorithms: median of {r['seeds']} "
        "seeds, with the lowest and highest.",
        "",
        "| Algorithm | Iterations | Nodes visited | Exploitability | Range |",
        "|---|---|---|---|---|",
    ]
    for c in r["convergence"]:
        for row in c["checkpoints"]:
            spread = f"{row['min']:.2g} to {row['max']:.2g}" if c["runs"] > 1 else ""
            out.append(
                f"| `{c['algorithm']}` | {row['iterations']:,} | {row['nodes_touched']:,} "
                f"| {row['exploitability']:.2g} | {spread} |"
            )
    out += [
        "",
        "The slope is fitted on log scales: -0.5 is the guaranteed rate, -1 is faster. "
        "Distance is the largest difference in any betting probability from the nearest exact "
        "equilibrium (first seed).",
        "",
        "| Algorithm | Slope | Value to player 1 | Distance | Nearest alpha |",
        "|---|---|---|---|---|",
    ]
    out += [
        f"| `{c['algorithm']}` | {c['slope']} | {c['value']} | {c['distance_to_equilibrium']} "
        f"| {c['alpha']} |"
        for c in r["convergence"]
    ]
    out += [
        "",
        "## Against simple opponents",
        "",
        "Exact winnings per hand, playing both seats equally often. The first column is what a "
        "perfect counter-strategy would win.",
        "",
        "| Opponent | Best possible | Exact equilibrium | `cfr+` | `external` |",
        "|---|---|---|---|---|",
    ]
    out += [
        f"| {m['opponent']} | {m['exploitability']} | {m['exact equilibrium']} | {m['cfr+']} "
        f"| {m['external']} |"
        for m in r["matches"]
    ]
    return "\n".join(out) + "\n"


def write(r: dict[str, Any], folder: str | Path) -> list[Path]:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    files = {"results.json": json.dumps(r, indent=1) + "\n", "results.md": markdown(r)}
    for name, text in files.items():
        (folder / name).write_text(text, encoding="utf-8")
    return [folder / n for n in files]
