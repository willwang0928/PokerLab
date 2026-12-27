# Development

## Testing

```bash
make test      # pytest + vitest
make lint      # ruff + TypeScript
```

- **Validation (v0.4.1):** `tests/reference.py` is an independent poker reference (a naive ranker and plain enumeration on card strings, no PokerLab code). The evaluator is checked against it on random seven-card hands, exact equity on two- and three-way spots with ties, and Monte Carlo error bars for calibration (95% intervals cover the exact value about 95% of the time over 300 seeds) and square-root convergence. Coaching numbers are checked against values derived by hand (a board that plays for everyone gives exactly 50% and EV(call) = +115 chips; the nuts give +430), together with the robustness and confidence rules, short-blind pot odds, and range-robust training answers.
- **Backend (pytest, 810+ tests):** runs resumed after an interruption equal uninterrupted ones, image downloads retry only passing errors, progress storage (survives restarts, only key hashes stored, idempotent unions, an interrupted batch writes nothing, profile isolation, quotas, corrupt or newer databases left untouched and reported, per-record validation over HTTP, games unaffected when storage is down), training (semi-bluff scenarios, practice verdicts identical to the review's, every concept generated at its difficulty margin, deterministic ids, no verdicts before answering, tendencies that change the answer, practice spots), coaching (grades against exact pot-odds cases, the documented EV formulas, the capped fold model, no optimality claims, reviews unchanged by the opponent's hidden cards and by the run-out, reproducible analyses, fuzzed random spots), deck and evaluator correctness (including exhaustive five-card frequencies), opponent modelling (statistics from public events only, shrinkage and minimum samples, decay, bounded adjustments, decisions unchanged by the human's hidden cards, legal play against every style, paired comparisons), difficulty levels (decisions that differ for stated reasons, decisions independent of the human's hidden cards, legality at every level, stronger levels beating Beginner, the expected-value formula), live all-in equity, the equity agent (exact pot-odds boundaries, legality, range estimates, a duplicate match against a random player), equity (exact results against an independent brute force, Monte Carlo accuracy within its standard error, overlapping ranges, reproducible seeds), range parsing, betting rules, illegal actions, side pots and odd chips, short-stack edge cases, AI legality, sessions, API robustness (locking, seeds, eviction), and full games played over HTTP. Randomized fuzz tests play thousands of 2–6 player hands and check chip conservation after every action.
- **Frontend (Vitest + Testing Library):** progress storage and sync (v0.3 migration with backup, migration that cannot be written, quarantine of unreadable data, two tabs merging, reset epochs, trimming that keeps unsynced records, storage-full reporting, linking, offline queueing, pulling from another device, refused records, resuming an interrupted upload, unknown keys, import and export), personalised learning (the skill model's posterior and intervals, promotion only on solid evidence, spaced-repetition scheduling and graduation, recommendations, mistake guides, the dashboard, persistence across reloads), training (feedback, retries not counted, difficulty and concept requests, table shortcuts blocked while training), the coach panel and the progress store (recommendations, leaks, trends, malformed storage), difficulty selection and the adaptation toggle, the tendencies panel, the equity panel (live and review modes, reveal timing, percentage formatting), betting controls, seats and hidden cards, sizing helpers, animations, accessibility (focus, dialogs, announcements), connection failures and keyboard shortcuts, the sound engine (against a fake AudioContext) and event-to-sound timing, saved settings, and app flows with a mocked API (deal → act → showdown → next hand, errors, game over).
- **Leak detection (v0.4.4):** `tests/test_leaks.py` checks the Wilson and two-proportion values against hand computations, small samples (a 75% rate from 4 chances is not a leak; 3 of 40 is normal variation), insufficient data, opportunities limited to where a leak can happen, low-confidence and range-dependent flags reported as uncertain, contradictory tags ignored, mixed pot-odds errors, strengths (guideline decisions never make one), identical reports for won, lost and hidden-card variants of the same hands, no opponent cards in the report, concentration by street and opponent level, trends and practice tracking that need significance, focused scenarios (river and large bets, reproducible ids, unchanged unfocused ids), the cached endpoint, the v0.4.3 summary migration, and resets. Frontend tests cover the dashboard section, the history links, the shared hook (reset, profile switch, errors), answer validation, recommendations, and the full Progress → hand → decision → practice → tracking workflow with a mocked API.
- **Calibration (v0.4.5):** `tests/test_calibration.py` checks the oracle against a hand-computed river call (calling 200 with no equity costs exactly 200), that simulated policies label their injected deviations and use only visible information, a short session through the real pipeline (reproducible), and synthetic streams with the requested rate. `tests/test_leaks.py` checks the exact binomial tails and Clopper–Pearson bounds against direct summation, Fisher tests against hypergeometric sums, Benjamini–Hochberg/Yekutieli on textbook examples, the design effect, clustered decisions counting for less, a low rate being a strength rather than a "possible" weakness, and multiple-testing behaviour. `tests/test_coach_audit.py` compares pot odds, river equity (against `tests/reference.py`), raise accounting with chips already in, a shove capped by a short stack, all-in calls, grade thresholds, hedged labels, the fold realisation rule and independence from undealt cards with values derived by hand. `tests/test_training_eval.py` checks the evaluation against simulated learners: a memoriser (no credit), a genuine learner, a difficulty change (no false decline), no change, and a hand-computed CMH statistic. The full calibration (`python -m pokerlab.calibration`, ~2 h on 8 cores) is not part of `pytest`.
- **Simulation Lab (v0.5.0):** `tests/test_lab.py` checks the t distribution against tables, Holm and Welch–Satterthwaite on textbook cases, interval coverage on skewed synthetic results, that the clustered error restores coverage when sessions drift (the naive interval does not), that duplicate dealing gives each seat identical cards, button and board at both tables, that a deterministic strategy against itself cancels exactly, that results are identical whatever the session order or number of worker processes, that a standard run equals a duplicate run's first table, that mirror matches cover zero about 95% of the time (40 seeds, both dealing modes), that duplicate and standard estimates agree, round-robin antisymmetry, the job queue (cache reuse across experiments, cancellation keeping finished sessions and never caching partial results, the queue limit, failures), the API (validation, polling, CSV totals that match the estimate) and the CLI, and that worker processes exit when the server is killed. `python -m pokerlab.lab.validate` reproduces the larger validation in [`docs/lab/validation.md`](lab/validation.md). Frontend tests cover the setup (families, mirror matches, round robins, estimates, the session warning, server validation messages), live progress and stopping, finished head-to-heads, round-robin league and matrix, and lost or unreachable servers, against reports generated by the real backend.
- **Deployment:** `tests/test_backup.py`, `test_web.py`, `test_isolation.py` and `test_limits.py` cover backups and restoring, the served frontend and its headers, separation between users, and rate, size and time limits. `deploy/smoke-test.sh` checks a running password-protected stack from outside.
- **CI:** GitHub Actions runs lint, tests and a production build on every push and pull request (Python 3.11–3.13), builds the Docker image, deploys the password-protected stack with `deploy/pokerlab.sh`, runs the smoke test, rolls back, and checks that a missing secret keeps the site closed.

## Architecture

```
backend/pokerlab/
├── cards.py          Card, Rank, Suit, Deck            ← shared by every variant
├── evaluator.py      5–7 card hand ranking (reference) ← shared by every variant
├── fasteval.py       table-driven integer hand scores  ← hot loops (equity)
├── ranges.py         starting-hand range notation      ← hold'em
├── equity.py         exact / Monte Carlo all-in equity, CLI
├── engine/
│   ├── actions.py    Action, LegalActions, errors      ← generic betting vocabulary
│   ├── pots.py       side-pot layering, pot splitting  ← generic
│   └── holdem.py     HoldemHand state machine + events ← variant-specific
├── ai/
│   ├── base.py       Agent interface, Observation (no hidden info), legality guard
│   ├── strength.py   preflop/postflop strength heuristics
│   ├── heuristic.py  basic rule-based opponent (v0.1)
│   ├── preflop.py    169 hand classes, ranking, "top X%" ranges (+ preflop_data.py)
│   ├── range_model.py  opponent range estimate from public actions
│   ├── equity_agent.py equity agent, configured by an AgentProfile
│   ├── difficulty.py Beginner / Intermediate / Advanced / Expert, make_agent()
│   ├── blueprint.py  the strategy learned by self-play (blueprint_agent.py plays it)
│   ├── match.py      duplicate-deal and paired agent-vs-agent evaluation (+ CLI)
│   ├── player_model.py opponent statistics (VPIP, PFR, fold to bet, ...) from public events
│   ├── adaptation.py bounded, explained adjustments from those statistics
│   ├── styles.py     fixed leaky player styles for experiments
│   ├── experiments.py adaptive vs non-adaptive controlled matches (+ CLI)
│   └── random_agent.py
├── coach/
│   ├── analysis.py   grade one decision from the player's own view: range, equity, EV per option
│   ├── review.py     post-hand reviews, decision quality vs result, opponent tendencies
│   ├── spot.py       a decision point as public data, replayed through the engine
│   ├── training.py   scenario generation by concept and difficulty, grading, practice spots
│   └── leaks.py      leak report: evidence rules, statuses, concentration, trends, practice follow-up
├── lab/              AI Simulation Lab (v0.5.0): strategies, reproducible sessions, duplicate dealing,
│                     statistics (t / clustered intervals, Holm), reports, background jobs, CLI, validation
├── analytics.py      performance analytics over saved hands (v0.4.8)
├── history.py        hand-history records (public data only), exact replay and validation, summaries
├── session.py        heads-up match: hand sequencing, AI turns, per-seat views, log, coach
├── storage.py        SQLite progress store: profiles (hashed keys), append-only records, integrity checks
├── backup.py         verified backups and restoring
├── decisions.py      the decision log: rows, training/evaluation split, tendencies, export (docs/decision-data.md)
├── cfr/              Kuhn poker: exact solution, CFR solvers, playable agents, training (docs/cfr.md, docs/kuhn.md)
└── api/              FastAPI app, schemas, session store, ownership, rate limits, static files and headers

frontend/src/
├── hooks/usePokerGame.ts   API calls + step-by-step animation playback
├── hooks/useGameSounds.ts  plays table sounds from the same event stream
├── components/             Table, Seat, PlayingCard, ChipStack, ChipFlights, ActionBar, HandLog, SettingsMenu, modals,
│                           EquityPanel, TendenciesPanel, CoachPanel, DecisionDetail, TrainingView, ProgressDashboard, SkillMeter,
│                           HistoryView, HandReplayer, LeakPanel, AnalyticsView, LabView, LabResults, LabCharts, KuhnView, KuhnCharts
├── hooks/useLeakReport.ts  the leak report, fetched once and shared by Progress, History and training
└── lib/                    API client, betting and card helpers, motion timing, sound engine and cues, progress store,
                            skills (skill model, adaptive level, spaced repetition, recommendations),
                            store (local persistence, migration, quarantine), sync (server sync), hands (hand queue, filters),
                            leaks (practice plans and links for leak findings), analytics and lab (display helpers)
```

**How a turn works.** The server holds all game state. Each request (`POST /api/sessions/{id}/actions`) applies the human's action, then lets the AI act until it is the human's turn again or the hand ends. The response contains the final state plus a list of `steps`. Each step is an engine event paired with a state snapshot taken right after it, so the UI can replay the AI's moves, new streets and showdowns one at a time. Opponent hole cards are left out of every snapshot until they are shown down.

**Extensibility.**
- New variants reuse cards, the evaluator, actions and pot logic, and add their own hand state machine.
- New AI strategies implement `Agent.decide(observation, legal_actions)`.
- `HoldemHand` already supports more than two players, ready for multi-way tables.

### API

Games (`/api/sessions/...`) and Lab experiments (`/api/lab/experiments...`) belong to the browser that created them. Each request must carry that browser's anonymous client key in the `X-PokerLab-Client` header (32–128 URL-safe characters; the frontend creates a random 256-bit key once and keeps it in local storage). Another client asking for the same game or experiment gets `404`, exactly as if it did not exist; a missing or malformed key gets `400`. Health, the Lab's strategy list and estimates, training, equity and profiles do not need it.

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/health` | Health check, including whether progress storage is available |
| `POST` | `/api/sessions` | Create a match (`starting_stack`, `small_blind`, `big_blind`, `player_name`, `difficulty` = `beginner`\|`intermediate`\|`advanced`\|`expert`, `adaptive`; `resume` = `{stacks, button, hand_number}` continues an interrupted match; with a profile key the opponent starts from saved hands; `seed` only when the server sets `POKERLAB_ALLOW_SEED`) |
| `GET` | `/api/sessions/{id}` | Current state (from the human's point of view) |
| `POST` | `/api/sessions/{id}/hands` | Deal the next hand |
| `POST` | `/api/sessions/{id}/actions` | `{"action": "fold"\|"check"\|"call"\|"bet"\|"raise"\|"all_in", "amount"?: raise-to total}` |
| `GET` | `/api/sessions/{id}/hands/{n}/review` | Coaching review of the latest finished hand (`404` while it is in progress) |
| `GET` | `/api/training/scenario` | `?difficulty=beginner\|intermediate\|advanced&concept=pot_odds\|draws\|value_betting\|bluffing\|bet_sizing\|preflop\|reads&seed?&focus?=large_bets\|river` → a scenario (no answers included) |
| `POST` | `/api/training/practice` | `{"spot": {...}, "difficulty"?, "chosen"?}` → a scenario from a reviewed decision |
| `POST` | `/api/training/answer` | `{"id", "choice"}` → grade, explanation and every alternative compared |
| `DELETE` | `/api/sessions/{id}` | End a match |
| `POST` | `/api/profiles` | `{"name"?}` → a new progress profile and its secret `key` (returned once) |
| `GET` | `/api/profile/decisions` | What the decision log holds, and action tendencies (training data only) |
| `GET` | `/api/profile/decisions/export` | All decision data as a zip file |
| `GET` / `PATCH` / `DELETE` | `/api/profile` | The profile for `Authorization: Bearer <key>`, with record counts; rename; delete it and all its records |
| `GET` | `/api/profile/records` | `?limit` → the most recent records of each kind, oldest first |
| `POST` | `/api/profile/records` | `{"answers": [...], "decisions": [...]}` (≤ 2,000 each) → added, accepted and per-record rejection reasons; repeats are no-ops |
| `POST` | `/api/profile/hands` | `{"hands": [...]}` (≤ 200) → hand records validated and replayed one by one; added, accepted and per-record rejection reasons |
| `GET` | `/api/profile/hands` | `?limit` → summaries of saved hands, newest first, with the total |
| `GET` | `/api/profile/leaks` | The leak report: leaks with evidence, conditions, trend, practice follow-up and recommendation; strengths; early signals; what lacks data |
| `GET` | `/api/profile/analytics` | `?difficulty?&last?` → performance analytics over saved hands: win rate with intervals, bankroll, all-in luck, earlier versus recent, positions, opponents and the 169 starting hands |
| `GET` | `/api/profile/hands/{id}` | One saved hand and its replay (the table after every event) |
| `GET` | `/api/lab/strategies` | Simulation Lab: the strategies, limits, defaults and worker count |
| `POST` | `/api/lab/estimate` | `{"strategies", "hands"?, "mode"?, "seed"?, "stack_bb"?, "session_hands"?}` → validated configuration and time estimate |
| `POST` | `/api/lab/experiments` | Same body → `202` and the queued experiment (`429` when too many are waiting) |
| `GET` | `/api/lab/experiments` | This client's recent experiments (the last 10, for up to 30 days; one queued or running per client, `429` for a second) |
| `GET` / `DELETE` | `/api/lab/experiments/{id}` | Progress, live data and, when finished, the full report; stop it (finished sessions are kept) |
| `POST` | `/api/lab/experiments/{id}/resume`, `/api/kuhn/runs/{id}/resume` | Continue a run that a restart interrupted (`409` when finished or from another version). `DELETE` on an interrupted run discards it |
| `GET` | `/api/lab/experiments/{id}/deals.csv` | Every deal's result for strategy A at each table, in bb |
| `GET` | `/api/sessions/{id}/hands/{n}/record` | The hand-history record of a recently finished hand (public information only) |
| `POST` | `/api/equity` | `{"players": ["AhKh", "QQ+,AKs"], "board"?, "dead"?, "iterations"?, "seed"?}` → equity, win, tie and standard error per player |

Each response includes `steps`: one event plus a state snapshot for every change, which the UI replays to drive its animations. Showdown events list each player's best five cards (`best`), and `pot_awarded` events list the winning cards (`cards`).

Illegal actions return `400` with an explanation. Out-of-turn or out-of-state requests return `409`. Interactive docs are served at `/docs`. With `POKERLAB_STATIC_DIR` set (as in the Docker image), the same server also serves the built frontend at `/`.
