# Project status

Where the project stands and what comes next, so that work can resume at any point. Updated
with every milestone. Version history: [`CHANGELOG.md`](../CHANGELOG.md).

## Current state (2026-12-26): finished

The final stabilization pass is done and development has stopped. **Do not start new
development, training runs, experiments or infrastructure work unless the user asks for it.**
Nothing is half-finished.

* PRs #1 to #5 are merged into `main`. No other work is open.
* `/Applications/PokerLab.app` is built from that code. Database schema 4 (unchanged by PR #5).
* Opponents: Beginner, Intermediate and Advanced (adapt, and start from the player's saved
  hands), Expert (a fixed benchmark).
* Saved progress, daily backups and earlier versions of the app are in
  `~/Library/Application Support/PokerLab`.

### The final pass

| Area | Checked | Result |
|---|---|---|
| Rules | 1,433 hands in full matches at all four levels: chips conserved, stakes and winner recomputed from the cards, button, bet limits, saved records replayed | No fault found |
| Hidden cards | Every view and event sent during those hands, and saved records of folded hands | No leak found |
| Connection | Fast play in the app itself | **Bug fixed:** the server hung up after 5 idle seconds, so a move at that moment could fail |
| Crash and restart | App force-killed four times, once in a hand | Database intact. **New:** the match continues from the last finished hand. One relaunch closed again by itself; three repeats did not, and no cause was found |
| Equity, expected value, CFR, exploitability, inference | Code read again; existing tests against exact answers, a linear program and known tables | No fault found |
| Expert's claims | Holm correction over its ten benchmark results | Nine hold at 5%; the lead over Advanced at 50 big blinds is not established |

### What cannot be recovered or is not known

* A hand in play when the app stops is void: its cards exist only in the server's memory. The
  match continues without it, so quitting in a losing hand takes it back.
* Lab experiments and Kuhn training runs live in memory. They are not resumed after a restart,
  but the same settings and seed give the same result again. Kuhn runs take at most a minute.
  Learning Expert's strategy (about 40 minutes) has no checkpoints either.
* Whether remembering the player makes an opponent stronger has not been measured.
* Expert's distance from an equilibrium of Hold'em is unknown, and no result here is about
  strong human players.

## Finished

| Milestone | Where | Summary |
|---|---|---|
| Hold'em trainer, coach, history, analytics, Lab, Mac app | 0.1 to 0.5 | See the changelog |
| Decision log | PR #1, [`decision-data.md`](decision-data.md) | Every decision saved before the reply; training and evaluation split; export; daily backups (schema 3) |
| CFR research | PR #1, [`cfr.md`](cfr.md) | Exact Kuhn solution; five CFR variants measured against it |
| Startup and presentation | PR #3 | Loading screen, main menu, match statistics, bet sizes by street |
| Expert opponent | PR #4, [`opponents.md`](opponents.md) | A strategy learned by self-play; beats every earlier level in the Lab at 100 big blinds; its lead over Advanced at 50 is not established |
| Final stabilization | PR #5 | Connection fix, continuing a match, opponents that remember, README |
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

## Ideas for later

None is started or planned.

1. **An opponent that does both.** Start from Expert's strategy and lean towards what the player
   model has established, in proportion to the evidence. Keep it only if it measures better
   against weak styles without losing to Advanced or Expert.
2. **Test the memory between matches** on the decision log's evaluation split, once there are
   enough saved matches.
3. **Leduc poker** (the solvers work on any `Game` in `cfr/tree.py`), where exact exploitability
   is still possible.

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
