# Project status

Where the project stands and what comes next, so that work can resume at any point. Updated
with every milestone. Version history: [`CHANGELOG.md`](../CHANGELOG.md).

## Finished

| Milestone | Where | Summary |
|---|---|---|
| Hold'em trainer, coach, history, analytics, Lab, Mac app | 0.1 to 0.5 | See the changelog |
| Decision log | PR #1, [`decision-data.md`](decision-data.md) | Every decision saved before the reply; training and evaluation split; export; daily backups (schema 3) |
| CFR research | PR #1, [`cfr.md`](cfr.md) | Exact Kuhn solution; five CFR variants measured against it |
| Playable Kuhn agents | PR #2, [`kuhn.md`](kuhn.md) | Play, train, save, compare; Kuhn decisions in the log (schema 4) |

## Findings to build on

* CFR+ reaches an exploitability of 0.00009 after 1,000 iterations on Kuhn poker, plain CFR 0.007.
* Head-to-head results do not measure quality; exploitability does. Report both.
* An equilibrium wins less from weak players than a strategy aimed at them.
* Small edges need very many hands, so use exact values where the game allows it.
* Texas Hold'em equities and coaching remain estimates. None of this makes them optimal.

## Next, in this order

1. **Leduc poker.** Six cards, two betting rounds, a public card, several hundred
   information sets. The solvers work on any `Game` in `cfr/tree.py`; this needs the rules, a check of
   the tree size and of the known game value (published as about -0.0856 for the first player; to be confirmed), and probably
   speed work, as the tree is over a hundred times larger. Done when CFR+ and the linear program
   agree.
2. **Bayesian opponent modelling, on Kuhn and then Leduc.** Put a prior on the opponent's
   information-set frequencies, update it from the decision log, and play a response that limits
   how exploitable it becomes. The truth is known here, so it can be tested properly: fit on the
   training split, score on the evaluation split, and compare with equilibrium play.
3. **Reinforcement learning on the same games.** Tabular methods first, then a small network
   (neural fictitious self-play or Deep CFR), always scored by exact exploitability. Needs a
   decision about adding a library such as PyTorch, which is large for this Mac.
4. **Stronger Hold'em agents.** Start with a restricted game (push or fold with short stacks),
   where card abstraction and equilibrium can be checked. Then abstraction and depth-limited
   search. A full Hold'em solution is not a goal.

## Pending and paused

* Azure deployment: paused. Nothing is deployed and nothing was bought.
* The decision log's split is by session, so with few sessions it can be very uneven.
* The macOS app is not signed with an Apple developer certificate (local use only).

## Working notes

* The database upgrades itself when opened, and older versions cannot open it afterwards. Before
  installing a version with a new schema, keep a backup and a copy of the installed app in
  `~/Library/Application Support/PokerLab/rollback-*`. To go back: quit the app, run
  `python -m pokerlab.backup restore FILE --db DATABASE`, and put the old app back.
* Test the Mac app under another name, port and folder (overrides in `macos/build.sh`).
  Snapshots taken by its test hook show every card face down; that is the snapshot, not the app.
