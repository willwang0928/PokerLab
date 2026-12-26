# Learning the Expert opponent's strategy

`train.c` learns a heads-up No-Limit Hold'em strategy by playing against itself. The result is
`backend/pokerlab/ai/blueprint.zip`, which the app only reads. How well it plays, and what it
does not do: [`docs/opponents.md`](../../docs/opponents.md).

```sh
research/blueprint/build.sh WORKDIR     # about 40 minutes and 400 MB on a 4-core laptop
```

The same seed and number of hands give the same strategy; each stack depth is learned by one
thread. It is in C because it plays hundreds of millions of hands, which Python cannot do in
reasonable time. Nothing else in PokerLab needs a compiler to run.

## Method

1. **Hand groups** (`train buckets`). For every flop, turn and river, up to a renaming of suits,
   every hand gets its chance of beating a random hand on the river, averaged over the cards to
   come, and the average of that chance squared. The second is larger for draws, which end up
   either strong or worthless. Hands are split into 15 equal groups by the squared measure and
   each of those into 6 by the plain one. The app computes the same measures in Python; a test
   compares the strengths with the exact equity engine.
2. **Betting tree.** Before the flop: 2.5 and 9 big blinds, then pot-sized raises. After it: a
   small, a medium and a large bet, one raise size, up to three bets and raises. All-in is always
   possible. Eight stack depths from 5 to 200 big blinds, each its own game.
3. **Learning** (`train solve`). Monte Carlo counterfactual regret minimisation with external
   sampling (Lanctot et al., 2009) and linear weighting, 40 million deals per depth. This is the
   same idea as the exact CFR on Kuhn poker in `pokerlab/cfr`, with sampled cards.
4. **Trembling hand.** While one player learns, the other makes a random move 5% of the time.
   Without this, answers to moves that good play avoids are never learned. An early version
   called a 40-blind raise with 5♦4♦ for that reason.

## Known simplifications

* A group does not remember the earlier streets, and hands in it are played alike.
* The average strategy is stored in fifteenths.
* The distance from equilibrium inside the small game was not measured, and in real Hold'em it
  is unknown.
