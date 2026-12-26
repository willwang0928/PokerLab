"""Game-theory research: exact evaluation and counterfactual regret minimisation (CFR).

The mathematics is in the first five modules and knows nothing of the application. The last
three let people play, train and compare Kuhn poker agents in it. Texas Hold'em does not use
any of this. See ``docs/cfr.md`` and ``docs/kuhn.md``.

* :mod:`.tree`      two-player zero-sum games in extensive form, checked for perfect recall
* :mod:`.kuhn`      Kuhn poker with any deck size, and its known equilibria
* :mod:`.evaluate`  expected value, best response, exploitability (exact with fractions)
* :mod:`.lp`        exact equilibria by linear programming, independent of CFR
* :mod:`.solvers`   CFR, CFR+, external- and outcome-sampling MCCFR
* :mod:`.agents`    fixed, exact and trained agents; exact comparison
* :mod:`.training`  training runs with checkpoints, in the background
* :mod:`.play`      hands against an agent, and matches between agents
* :mod:`.study`     the experiments behind ``docs/cfr/results.md``
"""
