"""Game-theory research: exact evaluation and counterfactual regret minimisation (CFR).

A command-line research module, separate from the game, the server and the Lab. Nothing in
the application imports it. See ``docs/cfr.md``.

* :mod:`.tree`      two-player zero-sum games in extensive form, checked for perfect recall
* :mod:`.kuhn`      Kuhn poker with any deck size, and its known equilibria
* :mod:`.evaluate`  expected value, best response, exploitability (exact with fractions)
* :mod:`.lp`        exact equilibria by linear programming, independent of CFR
* :mod:`.solvers`   CFR, CFR+, external- and outcome-sampling MCCFR
* :mod:`.study`     the experiments behind ``docs/cfr/results.md``
"""
