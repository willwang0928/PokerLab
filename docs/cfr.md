# Game theory research: CFR on Kuhn poker

`pokerlab/cfr/` computes equilibrium strategies for small two-player zero-sum games and
measures exactly how far from equilibrium any strategy is. The **Kuhn** tab lets you
play and train these agents ([`kuhn.md`](kuhn.md)). The Texas Hold'em opponents do not use them.

```sh
cd backend
.venv/bin/python -m pokerlab.cfr                      # print the results (about 20 s)
.venv/bin/python -m pokerlab.cfr --out ../docs/cfr    # regenerate docs/cfr
```

Results: [`cfr/results.md`](cfr/results.md).

## Why Kuhn poker

Kuhn poker has three cards, one bet and 12 information sets, and its complete solution is
known. Every number an algorithm produces can therefore be checked against the truth, which
is not possible for Texas Hold'em.

## Method

* **Exploitability** is what a perfect opponent would win per hand, playing each seat equally
  often. It is zero exactly at a Nash equilibrium. It is computed over the whole game tree,
  not simulated, so it has no sampling error.
* **Exact solution.** A linear program in sequence form, solved in fractions. It shares no
  code with the CFR solvers. Exploitability of exactly 0 confirms the answer.
* **CFR** repeatedly shifts each decision towards the actions it regrets not having taken.
  The *average* strategy approaches equilibrium. Five variants are compared: `cfr`, `cfr-alt`
  (players take turns), `cfr+`, and two that sample hands (`external`, `outcome`).

## Findings

* The value of the game to the first player is exactly -1/18 ante per hand. The linear
  program also gives the range of each first decision over all equilibria: the first player
  may bluff the jack anywhere from 0 to 1/3 of the time, the second player has no freedom.
* All five algorithms approach equilibrium. After 10,000 iterations exploitability is 0.0023
  for `cfr`, 0.00011 for `cfr-alt` and 0.0000096 for `cfr+`.
* Plain CFR and both sampled variants converge at about the guaranteed rate, 1/sqrt(T)
  (slopes -0.48 to -0.54). Taking turns and `cfr+` are faster **here**; the general guarantee
  is still 1/sqrt(T).
* Sampling visits far fewer nodes per iteration, but for the same number of nodes `cfr+` is
  much more accurate in a game this small. Sampling pays off when the tree is too large to
  walk, which this study does not show.
* An equilibrium strategy does not lose on average, but it does not exploit weak opponents
  fully either: against a player who never bets or calls it wins 0.11 to 0.19 per hand of a
  possible 1.0.

## How it is tested

`tests/test_cfr.py` checks the published equilibria (exploitability exactly 0), best responses
against brute force over all 64 pure strategies of a player, the regret bound, and that one
sampled update equals the full update on average, by enumerating every random outcome.
The study is deterministic: the same code gives the same files.

## Limits

* Nothing here is a Hold'em strategy, and no Hold'em decision is compared with it yet. That
  needs a simplified Hold'em (grouped hands, few bet sizes) with its own error measurement.
* Python with explicit trees suits thousands of nodes, not millions.
* The guarantees are for two-player zero-sum games. They do not carry over to three or more
  players.
