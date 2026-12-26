"""The CFR module against independent facts: hand-made strategies, exact linear programming,
brute force over every pure strategy, and the regret bound."""

from fractions import Fraction as F
from itertools import product

import pytest

from pokerlab.cfr import evaluate as E
from pokerlab.cfr import lp, study
from pokerlab.cfr.kuhn import VALUE, Kuhn, equilibrium, equilibrium_distance
from pokerlab.cfr.solvers import ALGORITHMS, OutcomeSampling, make, regret_matching
from pokerlab.cfr.tree import CHANCE, TERMINAL, build


@pytest.fixture(scope="module")
def exact():
    return build(Kuhn(3))


@pytest.fixture(scope="module")
def tree():
    return build(Kuhn(3), float)


def test_the_tree_has_the_known_size(exact):
    assert (exact.nodes, len(exact.infosets), exact.payoff_range()) == (55, 12, 4)


@pytest.mark.parametrize("alpha", [F(0), F(1, 7), F(1, 3)])
def test_the_published_family_is_an_equilibrium(exact, alpha):
    p = exact.profile(equilibrium(alpha))
    assert E.expected_value(exact, p) == VALUE
    assert E.nash_conv(exact, p) == 0


def test_outside_the_family_is_exploitable(exact):
    assert E.nash_conv(exact, exact.profile(equilibrium(F(1, 3)) | {"Q:": {"b": 1}})) > 0


def test_best_response_equals_brute_force_over_pure_strategies(exact):
    profile = exact.profile(equilibrium(F(1, 5)))
    for i in exact.infosets:  # an arbitrary interior strategy
        profile[i.index] = [F(i.index + 1, 15), 1 - F(i.index + 1, 15)]
    for player in (0, 1):
        best = None
        mine = exact.of(player)
        for pure in product(range(2), repeat=len(mine)):
            p = list(profile)
            for i, a in zip(mine, pure, strict=True):
                p[i.index] = [F(int(a == 0)), F(int(a == 1))]
            v = E.expected_value(exact, p) * (1 if player == 0 else -1)
            best = v if best is None else max(best, v)
        assert E.best_response(exact, profile, player)[0] == best


@pytest.mark.parametrize("cards", [3, 4, 5])
def test_linear_programming_solves_exactly(cards):
    t = build(Kuhn(cards))
    value, profile = lp.solve(t)
    assert E.expected_value(t, profile) == value
    assert E.nash_conv(t, profile) == 0
    if cards == 3:
        assert value == VALUE


def test_the_equilibrium_family_is_complete(exact):
    form = lp.SequenceForm(exact, 0)
    ranges = {
        i.key: form.weight_range(form.solve()[0], (i.index, 1))
        for i in exact.of(0)
        if i.parent is None
    }
    assert ranges == {"J:": (0, F(1, 3)), "Q:": (0, 0), "K:": (0, 1)}


@pytest.mark.parametrize("t", [10, 300])
def test_cfr_respects_the_regret_bound(tree, t):
    s = make("cfr", tree).run(t)
    bound = sum(max(0.0, *r) for r in s.regrets) / t
    assert 0 <= E.nash_conv(tree, s.average()) <= bound + 1e-12


@pytest.mark.parametrize(
    "name, iterations, limit",
    [("cfr", 2000, 0.01), ("cfr-alt", 2000, 0.002), ("cfr+", 2000, 2e-4), ("external", 20000, 0.02),
     ("outcome", 50000, 0.06)],
)  # fmt: skip
def test_every_algorithm_approaches_equilibrium(tree, name, iterations, limit):
    p = make(name, tree, seed=1).run(iterations).average()
    assert E.exploitability(tree, p) < limit
    assert E.expected_value(tree, p) == pytest.approx(float(VALUE), abs=limit)
    assert equilibrium_distance(tree, p)[0] < 0.25


def _expected_regrets(tree, name, start):
    """Average regret change of one update, over every random outcome, by enumerating the
    sampler's choices instead of drawing them."""
    total = [[0.0] * 2 for _ in tree.infosets]
    for player in (0, 1):
        stack = [()]
        while stack:
            script = stack.pop()
            s = make(name, tree, initial_regrets=start)
            used, weight = [], 1.0

            def pick(probs, script=script, used=used, stack=stack):
                nonlocal weight
                k = len(used)
                if k < len(script):
                    a = script[k]
                else:
                    options = [j for j, p in enumerate(probs) if p > 0]
                    a = options[0]
                    stack.extend((*used, j) for j in options[1:])
                used.append(a)
                weight *= probs[a]
                return a

            s.pick = pick
            if name == "external":
                s._walk(tree.root, player, {})
            else:
                s._hand(player)
            for i in tree.of(player):
                for a in range(2):
                    total[i.index][a] += weight * (s.regrets[i.index][a] - start[i.index][a])
    return total


@pytest.mark.parametrize("name", ["external", "outcome"])
def test_sampled_regrets_are_unbiased(tree, name):
    start = [[1.0 + i.index % 3, 2.0] for i in tree.infosets]
    full = make("cfr", tree, initial_regrets=start).run(1)
    got = _expected_regrets(tree, name, start)
    for i in tree.infosets:
        want = [full.regrets[i.index][a] - start[i.index][a] for a in range(2)]
        assert got[i.index] == pytest.approx(want, abs=1e-9)


def test_same_seed_same_strategy(tree):
    a, b, c = (make("external", tree, seed=s).run(500).average() for s in (3, 3, 4))
    assert a == b != c


def test_regret_matching_and_bad_input(tree, exact):
    assert regret_matching([3.0, -1.0, 1.0]) == [0.75, 0.0, 0.25]
    assert regret_matching([-1.0, 0.0]) == [0.5, 0.5]
    with pytest.raises(ValueError):
        make("nope", tree)
    with pytest.raises(ValueError):
        make("cfr", exact)
    with pytest.raises(ValueError):
        OutcomeSampling(tree, epsilon=0)
    with pytest.raises(ValueError):
        exact.profile({**equilibrium(0), "J:": {"p": F(1, 2)}})


def test_imperfect_recall_is_refused():
    class Forgetful:
        """One player acts twice and forgets the first action."""

        def root(self):
            return ""

        def player(self, s):
            return CHANCE if s == "" else TERMINAL if len(s) == 3 else 0

        def chance(self, s):
            return [("c", F(1))]

        def actions(self, s):
            return ("a", "b")

        def next(self, s, a):
            return s + a

        def payoff(self, s):
            return 0

        def infoset(self, s):
            return len(s)

    with pytest.raises(ValueError, match="perfect recall"):
        build(Forgetful())


def test_a_small_study_is_reproducible_and_complete(tmp_path):
    small = {a: (10, 100) for a in ALGORITHMS}
    r = study.run(small, seeds=2)
    assert r == study.run(small, seeds=2)
    assert r["exact"]["value"] == "-1/18" and r["exact"]["exploitability"] == "0"
    for m in r["matches"]:
        assert -1e-9 <= m["exact equilibrium"] <= m["exploitability"] + 1e-4
    paths = study.write(r, tmp_path)
    assert all(p.stat().st_size > 500 for p in paths)


def test_holdem_does_not_use_the_kuhn_agents():
    """Kuhn poker is a separate mode: the opponents, coach and Lab never import it."""
    import subprocess
    import sys

    code = (
        "import sys, pokerlab.session, pokerlab.coach.review, pokerlab.coach.training,"
        " pokerlab.lab.jobs; print('pokerlab.cfr' in sys.modules)"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "False"
