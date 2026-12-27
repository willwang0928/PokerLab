# Decision data

PokerLab records every decision you make at the table, so that coaching, opponent models and
AI experiments can use it later. Everything stays in the PokerLab database on your own
computer or server. Nothing is sent anywhere else.

## What is recorded

One row per decision, saved before the server answers your move:

| | |
|---|---|
| What you could see | Your cards, the board, all betting so far, stacks, blinds, position, the opponent's tendencies from earlier hands |
| What you could do | Fold, check, the price of a call, the smallest and largest raise |
| What you did | The action, its size, whether it was all-in |
| Context | Session, hand, order within the hand, time, opponent level |

Expected values, recommended actions, confidence and mistake tags come from the coach's review
of the finished hand. They are stored with the hand and joined on export.

**Never in a row:** the opponent's cards, later board cards, or the result. Results are a
separate file in the export. A good decision often loses and a bad one often wins, so a
result is not evidence about a decision.

**Kuhn poker** decisions are logged the same way, marked `"game": "kuhn"`. Their values are exact
against the opponent's strategy, so they are stored in the row at once. They are counted and
exported separately ([`kuhn.md`](kuhn.md)).

## Where each part lives

| Question | Existing feature |
|---|---|
| Recurring mistakes | Leak report (Progress) |
| Win rate and change over time | Performance analytics (Stats) |
| Full hands with replay and grades | History |
| Every decision, including unfinished hands | Decision log (this page) |

## Reliability

* **Crashes.** A move that was answered is on disk, even if the server is killed straight
  after. The unfinished hand itself is not resumed.
* **No duplicates.** A decision's id comes from its session, hand and position in the hand.
  Saving it again does nothing.
* **Gaps.** If a decision could not be logged during play (no profile yet, disk problem), it is
  filled in when the finished hand is saved. Logging never blocks a move. A decision is lost
  only if logging failed *and* the hand was never finished or saved.
* **Updates.** Opening an older database adds the log and fills it from the saved hands, all or
  nothing. An older PokerLab refuses the upgraded file rather than damaging it; to go back,
  restore a backup.
* **Backups.** The Mac app backs up on opening and while running, when the last backup is over
  24 hours old, and at every update. The newest 14 are kept. Each is test-restored first. They
  are on the same disk, so copy one elsewhere now and then.
  Restore with `python -m pokerlab.backup restore FILE`, with the app closed.
* **Limit.** 200,000 decisions per profile. When it is full, new decisions are not logged and
  the Progress page says so. Nothing old is deleted.

## Export

Progress → Export decisions, or:

```sh
python -m pokerlab.decisions export --db ~/Library/Application\ Support/PokerLab/pokerlab.sqlite3 --out FOLDER
```

The zip has `decisions` and `outcomes` as JSON Lines for each split, a manifest with counts and
checksums, and a README describing the fields. It has no profile name or key.

## Training and evaluation

About 20% of sessions are set aside for evaluation. The choice depends only on the session id
and never changes. Whole sessions are assigned, because the opponent adapts within a session and
its hands are related. With few sessions the shares can be far from 80/20.

The tendencies in `GET /api/profile/decisions` use training data only. The leak report and
the performance analytics describe **all** your hands, so do not use them to choose or tune a
model that is then judged on the evaluation data.

## Limits of the estimates

They look one street ahead, assume a model of the opponent's range, and are not game-theoretic
solutions. The export carries these limits, each decision's confidence, and whether the verdict
holds for tighter and looser ranges. Unfinished hands have no estimates.

## What this makes possible, and what is not built

| Later step | What exists now | What is missing |
|---|---|---|
| Checking that remembering you between sessions helps | Situation, options and action for each decision | Enough data: far more matches than one player has |
| Supervised learning (predict your action) | Separate training and evaluation sets | Enough data: hundreds of hands at least |
| Reinforcement learning | Ordered decisions, results by hand | A training environment and method |
| Comparison with game-theoretic play | Exact tools for small games ([`cfr.md`](cfr.md)) | A solved, simplified Hold'em |
