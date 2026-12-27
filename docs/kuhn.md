# Kuhn poker: playing and training agents

The **Kuhn** tab lets you play a complete, solved poker game against trained agents, train
your own, and compare them. The solvers underneath are described in [`cfr.md`](cfr.md). The
Texas Hold'em opponents do not use any of this.

## The game

Three cards: king, queen, jack. Each player antes 1 and gets one card. The first player checks
or bets 1. Facing a bet, a player calls or folds. After a check, the second player may bet. The
higher card wins at showdown. Results are in antes.

## What you can do

* **Play** any agent. Seats alternate. After each hand, every decision you made is compared
  with the alternatives.
* **Train** with one of five algorithms and any number of iterations up to a limit (20,000 full
  or 500,000 sampled, at most 60 seconds). Checkpoints at 1, 2, 5, 10, 20, 50, ... show
  exploitability, game value, nodes visited and time. Each one is a playable agent.
* **Save** a run. All its checkpoints are kept in your profile (up to 100 runs) and are part of
  backups. An unsaved run is kept for up to 30 days
  (the last 10). One cut off by a restart can be resumed, with identical strategies, or discarded.
* **Compare** up to eight agents: exact winnings against each other, exploitability, and how
  often each bets in every situation. **Matches** simulate hands beside the exact answer.

Built-in agents: Random, Always bets, Never bets, King only, CFR after 10 iterations
("Beginner CFR"), external sampling after 1,000 ("Sampled CFR"), CFR+ after 1,000, and the exact
equilibrium with bluffing frequency 1/6.

## Method

**Strategies.** An agent is twelve numbers: the probability of betting or calling at each
information set (own card and betting so far).

**Hidden information.** The agent's only inputs are the name of its own information set and a
random number. There is no argument through which your card could reach it. Tests check that
everything it receives contains only its own card, and that its play is the same whichever card
you hold. Your screen gets the agent's card only after a showdown.

**The value of a decision** is its expected result given your card, the betting and the
opponent's strategy, with best play afterwards. The odds of the hidden card follow from Bayes'
rule: an opponent who bets only kings has a king when they bet. It is calculated over the whole
game tree. Neither the actual hidden card nor the result enters it. Playing the higher value
everywhere earns exactly the best-response value (tested).

This is the value against *this opponent*. "Perfect play" beside it is the range over all
equilibria. The two differ against a weak opponent: folding a queen to a bet is right against
someone who bets only kings.

**Exploitability** is what a perfect opponent would win per hand on average over both seats.

**Match intervals** are 95% normal intervals over pairs of hands with the seats swapped. In 200
repeated matches of 1,000 hands they contained the exact result in 90% or more (tested).

## Results

Exact winnings of the row against the column, in antes per hand
(`python -m pokerlab.cfr --agents`):

| Agent | Exploitability | vs Random | vs Always bets | vs Never bets | vs King only | vs Beginner CFR | vs Sampled CFR | vs CFR+ | vs Exact equilibrium |
|---|---|---|---|---|---|---|---|---|---|
| Random | 0.45833 | 0 | -0.375 | +0.500 | -0.042 | -0.242 | -0.156 | -0.147 | -0.139 |
| Always bets | 0.33333 | +0.375 | 0 | +1.000 | 0 | -0.230 | -0.101 | -0.111 | -0.111 |
| Never bets | 1.00000 | -0.500 | -1.000 | 0 | 0 | -0.281 | -0.200 | -0.183 | -0.167 |
| King only | 0.25000 | +0.042 | 0 | 0 | 0 | +0.096 | +0.005 | 0 | 0 |
| Beginner CFR | 0.09621 | +0.242 | +0.230 | +0.281 | -0.096 | 0 | -0.025 | -0.032 | -0.035 |
| Sampled CFR | 0.02005 | +0.156 | +0.101 | +0.200 | -0.005 | +0.025 | 0 | -0.002 | -0.002 |
| CFR+ | 0.00009 | +0.147 | +0.111 | +0.183 | 0 | +0.032 | +0.002 | 0 | 0 |
| Exact equilibrium | 0.00000 | +0.139 | +0.111 | +0.167 | 0 | +0.035 | +0.002 | 0 | 0 |

Exploitability by iterations (seed 1; time on a 4-core Intel Mac at 20,000):

| Algorithm | 10 | 100 | 1,000 | 10,000 | 20,000 | Time |
|---|---|---|---|---|---|---|
| cfr | 0.0962 | 0.0257 | 0.0073 | 0.0023 | 0.0016 | 1.8 s |
| cfr-alt | 0.0687 | 0.0082 | 0.00094 | 0.00011 | 0.000072 | 3.0 s |
| cfr+ | 0.0327 | 0.0012 | 0.000087 | 0.000010 | 0.000007 | 3.3 s |
| external | 0.2292 | 0.0880 | 0.0200 | 0.0093 | 0.0041 | 0.3 s |
| outcome | 0.4750 | 0.2492 | 0.0750 | 0.0445 | 0.0230 | 0.3 s |

The sampled rows are one seed each; [`cfr/results.md`](cfr/results.md) has several.

1. **Winnings do not measure quality.** *King only* breaks even against the exact equilibrium and
   beats *Beginner CFR*, yet a perfect opponent would win 0.25 a hand from it, more than twice
   what they would win from *Beginner CFR*.
2. **An equilibrium does not win the most.** *Beginner CFR* takes 0.242 from *Random*; the
   equilibrium takes 0.139. Equilibrium play guarantees the game value; it does not go after
   mistakes. That is the case for opponent modelling.
3. **Luck hides small edges.** One hand has a standard deviation of about 1.4 antes. The
   equilibrium's edge over *Random* needs about 400 hands to exceed its 95% interval, over
   *Beginner CFR* about 6,000, and over *Sampled CFR* more than a million.

## Your data

Decisions go into the [decision log](decision-data.md) as you make them, marked
`"game": "kuhn"`, with the same rules as Hold'em: split into training and evaluation by session,
no hidden card and no result in the row. Finished hands are stored separately. They do not count
towards your Hold'em statistics, leaks, coaching or history. The export has them in
`kuhn_decisions.*.jsonl` and `kuhn_outcomes.*.jsonl`.

## Limits

* Kuhn poker has one bet, one round and three cards. Nothing here says how an algorithm would do
  in Hold'em, where exploitability cannot be computed this way.
* The agents have fixed strategies. They do not learn from you.
* Decision values use the opponent's exact strategy, which a real player would have to guess.
* Your betting frequencies are compared with ranges that move together: being inside every range
  is not proof of balanced play. With few hands the intervals are wide.
* A game in progress is lost when the server restarts. Decisions already made are kept.
