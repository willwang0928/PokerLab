# Project status

Where the project stands and what comes next, so that work can resume at any point. Updated
with every milestone. Version history: [`CHANGELOG.md`](../CHANGELOG.md).

## Current state (2026-12-26): development paused

The user paused development to conserve usage. **Do not start new development, training runs,
experiments or infrastructure work until they ask for it.** Nothing is half-finished.

* PRs #1 to #4 are merged into `main`. No other work is open.
* The installed `/Applications/PokerLab.app` was built from the last commit of PR #4 (`ca939e2`),
  whose app code is the same as `main`. Database schema 4.
* Opponents at the table: Beginner, Intermediate, Advanced (adapts), Expert (does not adapt).
* Saved progress, daily backups and earlier versions of the app are in
  `~/Library/Application Support/PokerLab`.

## Finished

| Milestone | Where | Summary |
|---|---|---|
| Hold'em trainer, coach, history, analytics, Lab, Mac app | 0.1 to 0.5 | See the changelog |
| Decision log | PR #1, [`decision-data.md`](decision-data.md) | Every decision saved before the reply; training and evaluation split; export; daily backups (schema 3) |
| CFR research | PR #1, [`cfr.md`](cfr.md) | Exact Kuhn solution; five CFR variants measured against it |
| Startup and presentation | PR #3 | Loading screen, main menu, match statistics, bet sizes by street |
| Expert opponent | PR #4, [`opponents.md`](opponents.md) | A strategy learned by self-play; beats every earlier level in the Lab at 100 big blinds; its lead over Advanced at 50 is not established |
| Playable Kuhn agents | PR #2, [`kuhn.md`](kuhn.md) | Play, train, save, compare; Kuhn decisions in the log (schema 4) |

## Findings to build on

* CFR+ reaches an exploitability of 0.00009 after 1,000 iterations on Kuhn poker, plain CFR 0.007.
* Head-to-head results do not measure quality; exploitability does. Report both.
* An equilibrium wins less from weak players than a strategy aimed at them.
* Small edges need very many hands, so use exact values where the game allows it.
* Solving single streets during play did not measurably beat Advanced; learning the whole hand
  offline did, and it is faster at the table.
* Test a new opponent against odd play too. A win over Advanced hid that the first Expert called
  absurd raises with weak hands.
* Texas Hold'em equities and coaching remain estimates. None of this makes them optimal.

## Roadmap, in this order, once development resumes

Priorities set by the user on 2026-12-26: Hold'em first. None of these has been started.

1. **Persistent, personal learning.** Carry the opponent's model of the player across sessions
   (Bayesian, from the decision log's training split, checked on the evaluation split), and
   coaching that says which recommendations are exact and which are estimates.
2. **An opponent that does both.** Start from Expert's strategy and lean towards what the player
   model has established, in proportion to the evidence. Keep it only if it measures better
   against weak styles without losing to Advanced or Expert.
3. **Gameplay audit, continued.** Several full matches in the app itself, with sound.
4. **Later, once the core game is strong:** Leduc poker (the solvers work on any `Game` in
   `cfr/tree.py`), other formats, advanced solvers, reinforcement learning scored by exact
   exploitability where that exists.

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
