# The Hold'em opponents, and how the strongest was made

| Level | How it decides | Adapts to you |
|---|---|---|
| Beginner | Its equity against any two cards. Overvalues its hand, rarely bluffs | no |
| Intermediate | Estimates your range from your actions and compares equity with pot odds | half strength |
| Advanced | Picks the bet with the highest estimated value against that range | fully |
| **Expert** | A whole-hand strategy learned by self-play, looked up by hand group, stack depth and betting | no |

None of them plays game-theory-optimal Hold'em. Expert approximates an equilibrium of a much
smaller game. The code is `pokerlab/ai/blueprint.py` and `blueprint_agent.py`; how it was
learned is in [`research/blueprint`](../research/blueprint/README.md).

## Results

Simulation Lab, duplicate deals, big blinds won per 100 hands with 95% intervals. The seeds
were new and the number of hands was fixed before the run.

| Opponent (100 big blinds) | Expert | hands | Advanced, before this work (10,000 hands) |
|---|---|---|---|
| Advanced | +22.6 (+6.1 to +39.1) | 20,000 | – |
| Intermediate | +33.4 (+20.1 to +46.8) | 20,000 | +51.0 (+31.4 to +70.7) |
| Calling station | +275.8 (+239.8 to +311.9) | 10,000 | +560.2 (+513.4 to +606.9) |
| Maniac | +375.4 (+328.2 to +422.7) | 10,000 | +362.0 (+310.0 to +414.0) |
| Rock | +55.8 (+36.8 to +74.9) | 10,000 | +53.7 (+45.2 to +62.3) |
| v0.1 bot | +19.8 (+4.3 to +35.3) | 10,000 | +41.2 (+25.7 to +56.7) |
| Beginner | +191.9 (+161.9 to +222.0) | 10,000 | not run |

| Expert against Advanced, by stack | bb/100 | hands |
|---|---|---|
| 20 big blinds | +13.6 (+2.8 to +24.4) | 10,000 |
| 50 big blinds | +11.4 (-6.1 to +28.9) | 10,000 |
| 200 big blinds | +71.9 (+32.3 to +111.4) | 10,000 |

**Harder to beat, not better at punishing mistakes.** Head to head Expert wins. Against the
calling station it wins half of what Advanced does, because Advanced learns to bet more for
value and stop bluffing, and Expert plays everyone the same. Against the other opponents the
intervals overlap. A player who calls too much will lose faster to Advanced.

At 50 big blinds the lead over Advanced is not established: the interval includes zero.

**Many comparisons.** These are ten tests, so some small p-value could be luck. With a Holm
correction over all ten, nine remain significant at 5% (the weakest: v0.1 bot and 20 big blinds,
adjusted p = 0.04; Advanced at 100 big blinds, 0.03). The one at 50 big blinds does not. The
intervals in the tables are not corrected.

The Advanced column was measured with other seeds, so compare it only roughly.

## What was wrong with Advanced

A test player that always bets one size, and gives up when raised, shows how an opponent copes
with pressure. Against a bet of *s* pots a pure bluff breaks even when it is folded to
*s* / (1 + *s*) of the time. Folding much more than that invites bluffs.

| Flop bet | Break-even | Advanced folds | Expert folds |
|---|---|---|---|
| ⅓ pot | 25% | 40% | 32% |
| ¾ pot | 43% | 58% | 41% |
| 1½ pots | 60% | 65% | 57% |
| 3 pots | 75% | 71% | 75% |

(835 to 1,088 flops per cell, so about ±3 points.) On the river Advanced folds 61% to a third of
the pot, Expert 32%. Other weaknesses found by reading the code: one raise size, no bluff-raises,
and the same play before the flop at any stack depth.

## What Intermediate and Advanced learn about you

They count nine public tendencies, such as how often you fold to a bet. Each estimate starts at
a reference value worth 12 observations, recent hands count more, nothing is used before 15
opportunities, small differences are ignored, and every adjustment has a fixed limit. Your cards
are used only when they were shown.

**Between matches** (from this version) a new match starts from your last 500 saved hands
instead of from nothing. All of it counts for half, because you may have changed and the other
matches had other opponents and stacks. The minimum of 15 applies after halving, so an old
tendency needs twice the evidence. The panel beside the table says how many hands were used.
Matches set aside for evaluation in the decision log are never used, so they stay available for a fair test.
Switching adaptation off switches this off too. Beginner and Expert show your statistics but do
not use them, so Expert stays a fixed benchmark. The Simulation Lab never uses your hands.

Whether remembering makes an opponent *stronger* against you has not been measured, and there are
far too few saved hands to measure it. The halving factor is a judgement, not a fitted value.

## What was tried

| Idea | Result against Advanced (without adaptation) | Kept |
|---|---|---|
| Solve the river between the two estimated ranges during play (CFR+) | −8 ± 29 | no |
| The same for turn and river | −1 ± 31 | no |
| The same from the flop on | +29 ± 37, at over twice the time | no |
| Self-play strategy, 40 hand groups, two bet sizes | +26 ± 34 (Advanced adapting) | replaced |
| 90 groups, more sizes, all-in always possible | +36 ± 29 (Advanced adapting) | replaced |
| The same, with a trembling hand and a check on the price of odd bets | the results above | **yes** |

Solving a street during play was correct in itself (it reproduces the known answers for a
polarised river bet) but did not measurably help. Its input, a rough guess at both ranges, is
the likely reason.

The last step came from a check that looked odd: the previous version won only +45 ± 85 from a
player who acts at random, because it sometimes called enormous raises with weak hands. Self-play
had never met such raises. The final version wins +326 ± 94 in the same test. A win over one
strong opponent had hidden this, which is why several kinds of opponent are tested.

## Limits

* Results are for two players with equal, fresh stacks, against these opponents. They say
  nothing about strong human players.
* Hands in one group are played alike, and unusual bet sizes are read as the nearest known ones.
  A player who studies it can find weaknesses.
* Its distance from an equilibrium of Hold'em is unknown.
* Expert does not learn from you. Combining it with what Advanced learns about you is an idea for later
  ([`status.md`](status.md)).

## Repeat it

```sh
cd backend
python -m pokerlab.lab expert advanced --hands 20000 --seed 601 --workers 6
```
