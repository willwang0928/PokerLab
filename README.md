# PokerLab

**PokerLab** is a poker platform that combines interactive play, game-playing AI, probability and game theory.
The first release, **v0.1**, is a fully playable game of **heads-up No-Limit Texas Hold'em** against a computer opponent. It runs on a rules-accurate Python engine behind a React interface.

> Virtual chips only. PokerLab does not involve real-money gambling.

![PokerLab table](docs/screenshot.jpg)

## Features (v0.1)

**Game engine**
- Standard 52-card deck with seeded Fisher–Yates shuffling. Cards are dealt one at a time from the left of the button, with burn cards.
- Full No-Limit betting: fold, check, call, bet, raise and all-in.
- Correct heads-up positions: the button posts the small blind and acts first preflop, then last on every later street.
- Minimum-raise rules. An all-in for less than a full raise does **not** reopen betting for players who have already acted.
- Raises are capped at what an opponent can actually call. Uncalled bets are returned.
- Main and side pots, split pots, and odd-chip distribution.
- Edge cases: short all-in blinds, all-in runouts, and automatic board runout once no further betting is possible.
- Fast 5–7 card hand evaluator (no brute-force combinations), cross-checked against brute force in the tests.
- Each hand emits an event stream (blinds, actions, streets, reveal, showdown, awards), which the UI animates.

**Computer opponent**
- Rule-based agent: Chen-formula preflop strength, a made-hand and draw heuristic postflop, pot odds, value bets, occasional slow-plays and bluffs.
- Every decision passes through a legality guard. The tests play thousands of hands to confirm the agent never makes an illegal move.

**Interface**
- Felt table with animated dealing, card flips, chip stacks, a dealer button, action bubbles and a turn indicator. The opponent shows a "thinking" pause before it acts.
- Betting controls: pot-fraction presets, slider, numeric input, ± big-blind nudges, and keyboard shortcuts (`F` / `C` / `R`, `Space` for the next hand).
- Live hand history, your current made hand ("Two Pair, Aces and Fours"), showdown reveals and winner banners.
- Automatic progression to the next hand with a countdown. You can turn it off and choose an animation speed.
- Game-over screen when a player busts, plus restart and new-game setup (name, stack depth, blinds).
- Responsive layout from phone to desktop, in a dark theme.

**v0.2.1 — Visual redesign**
- Redesigned cards with vector suit glyphs (no emoji or font substitution), framed court cards and a bordered card back.
- Casino-style chips with edge inserts, stacked in columns for larger pots.
- Seats rebuilt as nameplates over fanned hole cards. The action tag and made hand sit in a tag row under each nameplate.
- Textured felt with a betting line, a brass rail inlay, and a portrait-friendly table shape on phones.
- Hand history shows board and shown cards as mini cards.
- Bundled Inter and Playfair Display fonts, a unified dark surface system, and a reworked betting dock.

**v0.2.2 — Animations and interactions**
- Cards are dealt one at a time from a deck on the felt. Your cards land face down and turn over, and the flop lands face down before turning left to right.
- Chips fly from stacks to bets, from bets into the pot, back to the owner when a bet is uncalled, and from the pot to the winner. Stack counts roll to their new value.
- Each action has its own feedback: check, call, bet/raise, all-in and fold.
- At showdown the opponent's cards flip, the five cards that make the winning hand light up, and the rest are muted.
- Cards are collected between hands, and stale action tags clear when a betting round ends.
- Animation speed follows the speed setting. Instant speed and the OS "reduce motion" preference skip movement.

**v0.2.3 — Sound effects and customization**
- Subtle sounds for dealing, card turns, chips, checks, bets and raises, all-ins, folds, collecting bets and pushing the pot. Each sound is timed to its animation.
- Every sound is synthesised in the browser with the Web Audio API, so there are no audio files or licences involved. Small random variations and rate limits keep repeats from sounding mechanical or piling up.
- Audio starts only after your first click, tap or key press, as browsers require.
- Mute button in the header, plus a volume slider (with a preview sample) in the settings menu.
- Three table themes: classic green, midnight blue and burgundy.
- Sound, volume, theme, animation speed and auto-deal are saved in the browser and survive a refresh. Invalid saved values fall back to the defaults.

**v0.2.4 — Stability, accessibility and UX**
- Keyboard shortcuts no longer fire while you type in a field or while a dialog is open, and auto-deal waits while a dialog covers the table.
- If a request fails, the table re-syncs with the server. A lost game (for example after a server restart) offers a new game, and an unreachable server offers Retry.
- API hardening: per-session locking, client seeds disabled by default (`POKERLAB_ALLOW_SEED`), idle games expire, and finished games are evicted before live ones.
- The whole game can be played from the keyboard. Dialogs trap and restore focus, focus returns to the betting controls each turn, and every control shows a visible focus ring.
- Screen readers: your turn and options are announced, and cards in the hand history, stacks, bets and the dealer button all have text.
- Touch: larger tap targets on phones, no zoom when tapping inputs or tapping buttons quickly, and higher-contrast small text.

**v0.3.1 — Equity engine**
- All-in equity for 2+ players from known hands, **ranges** (`QQ+, AKs, T9s-65s, A5s-A2s, any`), any partial board, and dead cards. Split pots give each tied player an equal share, and results report win, tie and equity separately.
- **Exact enumeration** when the deal space is small (for example any flop or turn with known hands). Otherwise **seeded Monte Carlo**, which reports a standard error, a 95% interval and the seed that reproduces the run.
- Card removal is handled jointly. When ranges compete for the same cards, the whole deal is redrawn rather than drawing players one at a time, which keeps the estimate unbiased. A test shows that one-at-a-time drawing would miss by about 13 percentage points.
- A table-driven 5–7 card scorer, about 15× faster than the reference evaluator (≈1 µs per 7-card hand). It is checked against the reference evaluator and against the textbook counts for all 2,598,960 five-card hands (7,462 distinct hand values).
- Validated: exact results match an independent brute-force implementation. AhAs vs KhKs enumerates to the published 82.36% win, and AA vs a random hand gives about 85.2%.
- Command line: `python -m pokerlab.equity AhKh "QQ+,AKs" --board Qs7d2c`.

**v0.3.2 — Equity-driven opponent and equity review**
- New default opponent. On every decision it estimates your range from your actions, computes its equity against that range (exact or Monte Carlo), and compares it with the pot odds. Facing an all-in, it calls exactly when that is +EV against the estimated range. Unopened preflop pots use a precomputed ranking of all 169 starting hands.
- Opponent range model: preflop actions cap the range at "top X%" of hands, and postflop bets, raises and calls keep the stronger part of it while flush and open-ended straight draws stay in. The model is simple and explained in the code.
- Measured with a duplicate-deal match harness (every deal played twice with seats swapped, which cancels most card luck). Over 6,000 hands it beats the v0.1 opponent by **+32.5 ± 9.2 big blinds per 100 hands** (z = 3.5) and a random player by +323 ± 32. A decision takes about 14 ms (95th percentile 20 ms).
- **Equity review** after every showdown: both hands' equity before the flop, on the flop and on the turn. The preflop figure is a Monte Carlo estimate labelled with its 95% margin. Flop and turn figures are exact. Percentages never round a live chance to "0%" or "100%".
- `POST /api/equity` exposes the equity engine (2–6 players, hands or ranges, board, dead cards, optional seed), with limits that cap the work per request.

**v0.3.3 — Opponent difficulty levels**
- Choose **Beginner**, **Intermediate** or **Advanced** when starting a game. The header shows the current opponent. Each level changes *what the bot reasons about*, not just how random it is:
  - **Beginner** plays its own cards. It computes equity against any two cards instead of your likely range, so it overrates top pair, pays off big bets, chases draws at slightly bad prices, limps a lot and rarely bluffs.
  - **Intermediate** is the v0.3.2 opponent: it estimates your range from your actions and weighs its equity against the pot odds.
  - **Advanced** picks postflop bets by **expected value**. For each bet size it assumes you defend at the minimum defence frequency with the strongest part of your range, then bets only when that beats checking. It also reads checks as capping your range and needs less equity to call in position than out of position. It is a stronger heuristic, **not** a game-theory-optimal strategy.
- Measured with duplicate matches on seeds not used for tuning. Intermediate beats Beginner by +210 ± 20 bb/100 and Advanced beats Beginner by +452 ± 41. Advanced beats Intermediate by +28 ± 8.5 bb/100 over 7,000 hands (z ≈ 3.3, pooled over two runs; a single 3,000-hand run alone was +20 ± 12). Reproduce with `python -m pokerlab.ai.match advanced intermediate --deals 2000 --jobs 4`.
- Every level sees only public information. A test confirms that changing your hidden cards never changes the bot's decision.
- **Live all-in equity:** when both hands are turned up for an all-in, the equity panel updates street by street during the runout. Each new figure waits until its cards have turned over, and the post-hand review shows the same numbers.
- Equity panel fixes found in browser testing: the live view no longer reveals a flop or turn before it turns over, no longer flickers away on the river, and no longer appears at ordinary showdowns (where the post-hand review takes over).
- Faster ranges: `HandRange` sorts its combos once, with an integer key, instead of comparing cards in Python on every iteration.

**v0.3.4 — Adaptive opponent**
- Intermediate and Advanced now learn from how you play. They track nine statistics from the public betting only (never your cards, not even cards shown at showdown): VPIP, preflop raise, fold to a preflop raise, aggression, bet when checked to, raise against a bet, fold to a bet, went to showdown and won at showdown.
- **No overreacting.** Each statistic is a Beta-posterior estimate pulled towards a baseline (12 pseudo-hands of prior), is ignored until it has 15 opportunities, ignores deviations under 3 points, and forgets old hands (about a 150-hand memory) so it follows a player who changes style. Every adjustment is clamped.
- **What changes.** How often you bet when checked to, and how often you raise a bet, widen or narrow the range the bot assumes behind your bets and raises (frequent bettors get called lighter, rare bettors get more credit). Your preflop raise and VPIP rates rescale your preflop ranges. Your fold-to-bet rate sets how wide a range it assumes you call with, and against a player who rarely folds it bluffs less and bets thinner for value. Folding to preflop raises often makes it open more hands from the button.
- **Levels.** Beginner never adapts (your stats are still shown). Intermediate adapts at half strength, Advanced at full strength. Adaptation can be switched off on the start screen.
- **Explained.** A **Your tendencies** panel shows each stat against its reference, with sample sizes and a "needs 15" marker until it counts. It also lists the opponent's current adjustments and, after each hand, which of its decisions adaptation changed and why (worked out by re-running the decision without adaptation from the same random state).
- **Validated with controlled matches.** Adaptive and non-adaptive Advanced play their own copies of each opponent on identical cards, and the paired difference cancels most card luck (`python -m pokerlab.ai.experiments advanced --deals 2000 --jobs 8`). Results on seeds not used for tuning, 2,000 deals × 2 seats each, in bb/100:

  | Opponent (fixed style) | Adaptive | Non-adaptive | Difference |
  | --- | --- | --- | --- |
  | Aggressive (bets and raises too much) | +345 ± 47 | +79 ± 41 | **+266 ± 49** (z = 5.4) |
  | Passive (calling station) | +445 ± 33 | +355 ± 31 | **+90 ± 23** (z = 3.9) |
  | Folder (folds to most bets) | +52 ± 9 | +58 ± 11 | −6 ± 10 (no clear effect) |
  | Intermediate, non-adaptive (balanced) | +23 ± 14 | +15 ± 14 | +8 ± 15 (no clear effect) |
  | v0.1 basic bot | +60 ± 14 | +83 ± 18 | −23 ± 17 (z = −1.4, not significant) |
  | Random player | +381 ± 44 | +361 ± 45 | +21 ± 52 (no clear effect) |

  Adaptation clearly helps against the two leaky styles. Against the others the difference is within noise, and against the v0.1 bot the point estimate is negative, so it is not claimed to help there. Only Advanced was measured; Intermediate uses the same adjustments at half strength.

  Half of one adjustment was measured and removed. Bluffing more against players who fold often, and assuming they fold more to bets, cost 66 ± 17 bb/100 against the v0.1 bot and gained nothing even against the "folder" style. The other half stays: against a player who rarely folds, the bot bluffs less, bets thinner for value and expects fewer folds. Removing that half dropped the gain against the calling station from about +140 to +51 bb/100.

**v0.3.5 — Coaching and decision feedback**
- A **Coach** panel reviews every hand once it is over. Each of your decisions is graded *Good*, *Close call*, *Questionable* or *Likely mistake* (or *Not graded* when it cannot be estimated reliably), with a plain explanation, the key numbers (your equity, the equity you needed, the size of the opponent's estimated range) and every alternative side by side with its estimated EV in big blinds. "Show the maths" adds the equity source, the EV formulas, how the range was estimated, and the assumptions behind them.
- **Decision quality is kept apart from the result.** The verdict says "You won 300 chips, but 2 decisions gave up value" or "You lost 120 chips, but your decisions held up". Grades never change with the cards that came later.
- **No hindsight.** A decision is recorded with exactly what you could see when you made it: your cards, the board so far and the public betting. The opponent's cards are never an input, not even after a showdown, and a test confirms that changing them changes nothing in the review.
- **How decisions are judged.** The opponent's range is estimated from their actions with the same model the bots use, adjusted for their observed tendencies once there are enough hands (the coach tracks the bot just as the bot tracks you). Equity against that range is exact when the deal space is small, otherwise seeded Monte Carlo. Each option's EV is measured from the moment of the decision: calling is `equity × (pot + call) − call`; checking is `equity × pot`; bets and raises assume the opponent continues with the strongest part of their range at the minimum-defence frequency, and never assume more folds than against a pot-sized bet.
- **Honest limits.** These are one-street estimates, not solver output, and nothing is ever called optimal. Every grade carries a confidence level. Only pot-odds comparisons (call or fold) can be labelled *likely mistakes*. A verdict that rests on an assumed fold rate is at most *questionable*, and needs twice the margin. Bets larger than 1.5× the pot are not modelled and are left ungraded. Preflop re-raises and unopened preflop pots use clearly labelled guidelines instead of invented EVs.
- **Recurring leaks and progress.** Flagged decisions are tagged (calling without enough equity, folding when the price was right, checking strong hands, betting when behind, costly bet sizes, too loose or too tight preflop). The panel shows the leaks that keep recurring and compares your last 20 decisions with the 20 before. Progress is kept in the browser, so it carries across games and server restarts.

**v0.3.6 — Interactive training mode**
- A **Train** tab next to Play. Each scenario is a heads-up decision point with the board, the betting so far, pot, stacks and position. You pick one of the legal choices, and the feedback comes straight away: whether it was good, the numbers, and every alternative compared with its estimated EV, grade and explanation.
- **Six concepts** (seven since v0.3.7, with semi-bluffing): pot odds, drawing hands, value betting, bet sizing, preflop defence, and opponent tendencies. In tendency scenarios the opponent's stats are shown, and the spot is chosen so that those tendencies change the right answer.
- **Three difficulties.** Beginner gets clear-cut spots (the best choice wins by at least 20% of the pot), two or three choices, and a pot-odds hint. Intermediate adds draws, raises and bet sizes with an 8% margin. Advanced uses 3% margins and opponents with tendencies.
- **Personalised practice.** "Recommended for you" picks the next concept from your recurring leaks at the table, your recent training accuracy and concepts you have not tried, and says why it chose it.
- **Progress by skill:** first-try accuracy per concept (a good answer scores 1, a close one ½), the last 10 attempts, and how many table decisions in that concept were flagged.
- **Retry and compare.** "Try again" lets you take another answer on the same scenario (only the first counts towards progress), and the comparison shows how every choice would have scored.
- **Connected to real hands.** "Practise this spot" on any reviewed decision opens it as a training scenario.
- **How scenarios are made.** Cards are dealt at random and a betting line is played through the real engine, so every option is legal. The spot is analysed with the coaching engine and kept only if it teaches the concept at that difficulty; otherwise new cards are dealt. Scenario ids encode difficulty, concept and seed, so a scenario and its verdicts can be reproduced exactly and answers need no server state. There is no opponent hand in a scenario at all, and nothing about the answer is sent before you choose.

**v0.3.7 — Personalised learning and skill assessment**
- A **Progress** tab, next to Play and Train, with a single clear **Next practice** recommendation and its reason, plus estimated skill per concept, the trend of your first answers, recurring mistakes explained, the review schedule and your practice history. Progress can be exported as JSON or reset (after a confirmation).
- **Measured vs estimated.** Each concept shows plain counts (your first answers, and graded table decisions) next to an *estimated skill*. The estimate is a small Bayesian model: the chance of a good answer is `logistic(skill − difficulty)`, with difficulty −1 / 0 / +1 for Beginner / Intermediate / Advanced, a close answer counted as half, a Normal(0, 1.2²) prior, and the posterior's 80% range shown. Table decisions count at half weight, and only when the coach rated its confidence medium or high. No estimate is shown below 5 answers' worth of evidence. The dashboard says plainly that this measures agreement with PokerLab's one-street analysis, not real-money results, and that nothing is solver-verified.
- **Adaptive difficulty.** A new **Auto** level picks the difficulty per concept from the estimate. It moves up only when a pessimistic reading (the one-sided 80% lower bound) still expects a 60% score at the harder level, and back down after misses, rather than after a fixed number of hands. In practice that takes about 8 good Beginner answers in a row to reach Intermediate; 7 out of 10 stays at Beginner.
- **Spaced repetition.** A missed scenario brings its concept back as a *new* scenario (so you can't just remember the answer) after 10 minutes, then after 1, 3, 7 and 21 days with each success; a miss starts it again. Getting it right before it is due earns no credit. Confident mistakes at the table schedule a review too. Due reviews come first in "Recommended for you" and are marked **Review**.
- **Recommendations** come from due reviews first, then a weighting of recurring table leaks, low estimated skill and concepts with too little evidence, at your adaptive level.
- **Mistake explanations.** Each recurring leak links to the principle behind it, a concrete fix and your own numbers where they exist ("across 4 of these spots you had about 22% equity on average when a call needed 33%"), with a button to practise that concept.
- **Semi-bluffing**, a seventh training concept: checked to you with a draw while behind, bet or take the free card? Pure bluffs are not trained, because against a range that defends at the minimum-defence frequency they only break even, so the engine cannot say anything meaningful about them.
- **Consistent feedback.** Practising a reviewed decision now uses exactly the review's analysis (same seed, same samples, and the size you actually bet), so the training verdict always matches the review; a test checks this.
- Progress is still kept in the browser (the existing store, with new validated fields). Older saved progress loads unchanged.

**v0.4.0 — Reliable progress persistence**
- **Why a database now.** Until v0.3.7, progress lived only in the browser. That copy capped history at 600 decisions and 1,000 answers, dropped unreadable records without a word, swallowed "storage full" errors, was lost with cleared site data or a private window, and two open tabs could overwrite each other's new answers. Every PokerLab feature already needs the Python server, so a database there adds no new service to run. SQLite ships with Python, so there is also no new dependency.
- **Local first, server backed.** Progress is saved in the browser at once, so the app keeps working when the server is down, and synced to a SQLite database on the server in the background. The Progress tab shows where your progress is saved and whether it is synced; when the server is unreachable or its storage is down, records wait on the device and sync automatically, with retries backing off, once it is back.
- **No conflicts by design.** Progress is an append-only log of immutable records (graded decisions and first answers), each with a unique id. A sync is a union in both directions, and an upload that is repeated, interrupted or sent from two devices at once cannot lose or duplicate anything. Skill estimates, the review schedule, trends and leaks are all derived from that one log, so the coach, training and the dashboard always agree. The review schedule is recomputed rather than stored, so it can never drift from the history.
- **Profiles without accounts.** Each profile gets a random 256-bit key, shown on request for opening the same progress in another browser on the same server. The server stores only the key's SHA-256 hash, so the database file alone cannot be used to read or write a profile. Several players can keep separate profiles on one device and switch between them.
- **Validation everywhere.** Records are checked field by field on the device and again on the server (concept, grade, level, tags, finite numbers, timestamps in milliseconds, no unknown fields). One bad record never blocks the rest of an upload: the server stores the valid ones and returns the reasons for the others, which stay on the device marked as refused.
- **Nothing is deleted silently.** Records that fail validation, and unreadable saved data, are moved to a quarantine, reported on the Progress tab, and included in exports. A full or blocked browser store is reported instead of ignored. Local history is trimmed only beyond 20,000 records per kind, and never records that have not reached the server yet.
- **Safe migration.** On first start, v0.3.x progress is copied to a backup key, migrated (old decisions get stable ids) and queued for upload. The old copy is removed only once the new one has been written, and the migration says what it moved and what it kept aside.
- **Durable and recoverable server storage.** SQLite runs with WAL journaling and full synchronous writes, and each upload is a single transaction (all or nothing). If the database file is corrupt, unreadable or from a newer version, the server keeps serving games, reports progress storage as unavailable (`503`) and leaves the file untouched for recovery, rather than replacing it.
- **Two-tab safety.** Every save reads what is stored and merges it, so two tabs never erase each other's records. Tabs also pick up each other's changes live. A reset starts a new "epoch" so another tab cannot bring the deleted records back.
- **Failures mid-session.** A database error after startup (disk full, I/O error, a lock held too long) returns `503` like storage that never opened, so clients keep the records and retry. A sync that is in flight when the profile is reset (in this tab or another) is discarded rather than merged, so it cannot bring deleted records back.
- **Export, import and reset.** Export writes a JSON file (including any unreadable records); import merges a file from v0.3.x or v0.4 after validating it. Reset deletes the profile's progress on the device and on the server, and refuses to delete anything locally if the server copy cannot be deleted at that moment.

**v0.4.1 — Strategy validation and coaching accuracy**
- **Audit.** Hand evaluation, equity, pot odds and EV, betting rules, the opponent AI, coaching, training and skill assessment were reviewed. The evaluator, the equity engine and the betting engine had no defects; the confirmed problems were in the AI, the coach and the progress figures, and each now has a regression test.
- **Range robustness.** Every coaching verdict depends on an estimate of what the opponent holds. The coach now repeats the whole comparison against a *tighter* range (each bet, raise and call made with about a quarter fewer hands) and a *looser* one (about a third more, including weaker hands). The review shows all three equities and which option scores best for each. A decision is only called a likely mistake, and only gets high confidence, when the verdict holds for all three; otherwise it says that the answer depends on the range, and why.
- **Training answers that do not hinge on the model.** A scenario is only used if its right answer holds for all three ranges. (Before, about a quarter of Beginner pot-odds scenarios had an answer that a modestly tighter range reversed.) Scenario ids are now `v2.*`; old `v1.*` ids still load.
- **What kind of number is this?** The detailed view separates *exact* arithmetic (pot odds, chips at stake), *estimates* (equity against the estimated range, exact or Monte Carlo with its ± error shown), *model* values (bet EVs, which also assume a fold rate) and *guidelines*. Nothing is presented as solver output.
- **Fixes.**
  - Coach and AI: a forced big blind larger than the caller's stack counted chips that go back to the blind in the pot, overstating the pot odds; a big blind already all-in was graded (and played by the AI) with the unopened-pot guideline instead of pot odds, so the AI folded hands that had 3:1 to 6:1 odds.
  - AI: it demanded extra equity ("unrealised equity" margins) to call an all-in, where no later streets exist.
  - Opponent model: facing an all-in was counted as a chance to raise, understating raise frequencies.
  - Learning: with a fixed difficulty, a due review was offered at the wrong level and could never be cleared; "good or close" table figures were average credit (a close decision counted half) and "previous 20" could be a block of 10; "within normal variation" claims used thresholds about one standard deviation wide (now a two-proportion test at the 5% level); a recommendation reason claimed a concept was "one of your lowest" without comparing.
  - Hands made entirely by the board are labelled "(on the board)".

**v0.4.2 — Coaching quality and explainability**
- **Every decision as a lesson.** Reviews and training feedback now walk through the decision in steps: what you did, what you knew (your cards, the board, the pot and the price), what was *estimated* (their range, and what is known about this opponent), the maths with each step labelled *exact*, *estimate*, *assumption*, *model* or *guideline*, what scored better instead, and one principle to remember. The principle follows the actual comparison: a profitable call marked down because a raise scored higher is told about raising, not about folding.
- **Equity realisation.** Before the river, a call only wins its equity if the hand gets to showdown. The coach now shows the share of its equity a call must realise to break even (price ÷ equity). When that is between 70% and 110%, call-versus-fold verdicts become judgement calls: never a likely mistake, low confidence, with the reason stated. All-in calls are marked as realising their equity in full, and the river never uses this assumption.
- **Opponent evidence with sample sizes.** Each tendency read now shows its estimate, a rough 80% range and how many chances it is based on ("roughly 53–70% from 40 chances"). The detailed view lists every observed tendency, marks those with too few chances, and says plainly when the range comes from default tendencies because there is not enough data yet. Loose/tight, passive/aggressive and folding labels are only given when the interval excludes the reference.
- **Decision quality versus results** stays separate: grades never look at the opponent's hidden cards or the run-out, and the hand verdict says so when a good decision lost or a flagged one won.
- **Controlled scenarios.** A new test suite covers clear calls and folds, decisions at the pot-odds threshold, realisation-dependent folds, all-ins and stack depth, loose and tight opponents, small samples, unopened pots, hidden-card independence and reproducibility, with the numbers derived by hand in each test.
- Reviews saved by older versions (without lessons) still display.

**v0.4.3 — Hand history, replay and decision analysis**
- **Every finished hand is saved** to the profile's database on the server, with the coaching review computed during the hand. Hands are queued on the device first, so a hand played while the server is unreachable is uploaded with the next sync; a profile is linked to the server as soon as there is a hand to keep.
- **Public information only.** A hand record contains the blinds, button, starting stacks, your cards, every public event and the result. The opponent's cards appear only if they were shown (an all-in reveal or a showdown); a folded hand never appears. The server refuses uploaded records that contain opponent cards no event revealed.
- **Exact replays.** The server rebuilds the table after every event from the recorded events alone and checks every chip movement against the amounts the engine recorded (stacks, bets, pots, final stacks, chip conservation). A record that does not add up is refused, and a damaged stored hand is reported rather than replayed wrongly.
- **History tab.** A searchable list (a hand number, a starting hand such as `AK` or `AKs`, a card, words of your final hand) with filters for result, starting-hand strength, dates, showdown, large pots and flagged decisions. The replayer steps through the hand (buttons, play/pause, ← → Home End), jumps between your decisions, and at each one shows the table as you faced it, the coaching (judged with only what you could see then) and a button to practise the spot. Results and decision quality are shown apart.
- **Recurring weaknesses** across saved hands, measured against the decisions where each could happen, reported only with enough evidence (90% Wilson interval), with the hands that support them (superseded by the v0.4.4 leak report).
- **Migration.** The progress database moves from schema 1 to 2 by adding a `hands` table; existing profiles and records are untouched.

**v0.4.4 — Personalised leak detection and adaptive training**
- **Leaks backed by evidence.** The server reads the coaching grades of your saved hands and reports, for every kind of decision the coach can flag (calling without the odds, folding with them, missing value, betting when behind, bet sizes, preflop too loose or too tight), how strong the evidence is. A **leak** needs at least 10 chances at that decision, 3 confidently flagged ones, and a flagged rate whose 90% Wilson lower bound is at least 15%. Each decision type is measured against the decisions where it could happen, never against all of them.
- **What never counts.** Results, the opponent's cards and later streets are never read, so a lost pot is not a mistake. Only grades the coach made with medium or high confidence *and* that held for the tighter and looser range count. Grades that depended on an assumption (the range, equity realisation, a preflop guideline) are *uncertain*: if they are what would make a leak, it is shown as "the coach is not sure", not as a leak. A tag on a decision graded good is ignored.
- **Statuses, not just verdicts.** Every decision type is a *leak*, *uncertain*, *possible* (with what is missing: "6 more chances at this decision"), a *relative strength* (at least 20 confidently graded chances and a 90% upper bound of at most 12% flagged, counting uncertain flags against it), *ok*, or *insufficient data*. Below 20 graded decisions the report says it is too early overall. Errors in both pot-odds directions are reported as one finding ("estimating equity, not being too loose or tight").
- **Where it happens.** A leak names a condition it is concentrated in (large or small bets, a street, short or deep stacks, the opponent's level) when the 95% interval of the flagged rate there lies above the rate elsewhere.
- **Practice that targets it.** Each leak links to its training concept. When it is concentrated on the river or against large bets, generated scenarios are *focused* on that situation (scenario ids `v2.<level>.<concept>.<seed>.<focus>`). A focus fixes the situation, never the answer, and focused scenarios are graded by the same range-robust analysis as all others. Practice sessions stay on the leak with "Next" until you change the controls, and the recommendation on the Progress tab and "Recommended for you" put a supported leak first after due reviews.
- **Tracking improvement.** Practice answers record the leak they were aimed at. Each leak shows those answers' score, and its flagged rate at the table before versus since the first practice (and earlier versus recent half), with "improving" or "worsening" only when a two-sided two-proportion test at the 5% level says so and each side has at least 8 decisions; otherwise "no clear change" or "not enough decisions yet".
- **Connected views.** Progress → a leak's supporting hands (decision-time facts only: street, action, equity then and the price) → the History replayer at that decision → "Practise this leak" → focused training → back to Progress with the practice tracked. Decisions in the replayer that support a leak or an early signal say so.
- **Progress tab.** A new "Strengths and leaks" section; the old device-only "Recurring mistakes" list now appears only without a server profile, labelled "Recent flags", since it is not tested for recurrence.
- **Fix found in browser testing.** Strengths were first counted over all opportunities, so preflop guideline decisions (which can never be flagged confidently) made "playing too many hands preflop" look like a strength for a player who called every raise. Strengths now count only confidently graded decisions.
- **Data and migrations.** No schema change. Hand summaries gain a version (`sv: 2`) and each decision's range robustness; summaries stored by v0.4.3 are rebuilt from their record the first time they are read and saved (records themselves are untouched). Answer records may carry an optional `leak`; older answers stay valid. The leak report is cached per profile until the profile changes. `GET /api/profile/hands` no longer includes the v0.4.3 `weaknesses` block (use `/api/profile/leaks`).

**v0.4.5 — Coaching calibration, statistical reliability and training validation**

This release measures whether the coaching and leak detection are right, and fixes what
was not. Methodology and findings: [`docs/calibration.md`](docs/calibration.md); generated
numbers: [`docs/calibration/report.md`](docs/calibration/report.md).
- **Calibration harness** (`python -m pokerlab.calibration`). Fourteen simulated players with known, injected tendencies (calling too much, only on the river, only facing big bets, folding too much, bluffing too much or never, slow-playing, defending too wide preflop, two tendencies at once, a tendency that stops halfway, random play, and an opponent that changes) play the real engine against the real opponents; the real coach grades them, their hands become real history records, and the real leak detector reads them. An **independent oracle** plays the rest of each hand out from the exact state of a decision, with both players' real cards and true policies, after the chosen action and after the alternative, so it measures what a decision actually cost over every later street without using the coach's range or fold models.
- **Coaching errors found and fixed.** Facing a bet, the coach preferred raises valued only by its fold model over a call or fold that was sound on pot odds; played out, the player's choice did better (call instead of raise: +4.2 ± 1.5 bb per decision over 548 cases). Such raises are no longer held against the player or taught as the answer in training (scenario ids `v3`), and a fold is only tagged "folded with the odds" when the call itself paid. Pre-river "should have called" verdicts now need the call to pay at 50% equity realisation to be confident. After an all-in call the "one-street estimate" caveat is no longer shown. Calls without the odds were confirmed costly at every confidence level (−10.5 ± 1.2 bb), and high-confidence verdicts were well sized (coach −10.3, oracle −10.8 bb).
- **Statistics fixed.** v0.4.4 reported at least one false leak in 30–37% of histories where six kinds of decision sat at the threshold, named a concentration in about half of leaks that had none, treated decisions from the same hand as independent, and called a 4% flagged rate a "possible" weakness. The detector now uses exact binomial tests and Clopper–Pearson intervals on an effective sample size (decisions clustered in a hand count for less), Benjamini–Hochberg across weaknesses, Fisher exact tests with Benjamini–Yekutieli for conditions, Fisher exact tests for trends, and reports a weakness as *possible* only while its interval still reaches the threshold. On the same synthetic data (1,000 replicates): any false leak 37% → 3%, spurious concentrations 53% → 3%, false leaks with correlated decisions 13% → 3%; power for a 25% rate over 160 chances 94% → 92%, over 20 chances 40% → 23%.
- **Measured after the fixes, including what is still wrong.** On the same simulated hands the v0.4.5 coach's wrong-way categories (raises facing a bet, "folded with the odds", range-robust low-confidence flags) are no longer distinguishable from zero, calls without the odds stay confirmed (−10.6 ± 1.2 bb) and "missed value" is now confirmed modestly (−1.3 ± 0.9 bb). Still open: river bets flagged "overaggressive" actually did better (+2.4 ± 2.2 bb), as did the remaining "should have raised" flags (+7.1 ± 4.1 bb) and "fold instead of call" verdicts overall (+2.3 ± 2.1 bb); these appear in hand reviews but never produced a leak report. The stricter leak statistics cost recall on simulated players (30% vs 35% at 800 hands; calling station found in 48% vs 77% of 100-hand samples) with the same precision (84%; 100% against oracle-confirmed weaknesses) and no false report for the baseline player; the trade was kept for the error control it gives near the threshold. Calibration output is byte-for-byte reproducible from the seed.
- **Evidence labels.** Every finding is *supported weakness*, *possible weakness*, *uncertain*, *supported strength*, *no clear weakness* or *insufficient evidence*. Intervals are labelled 90% confidence intervals for the flagged rate ("not the chance that you have a leak"), and the report says that a supported weakness means the coach keeps flagging these decisions, not that they are proven wrong. Low-confidence grades read "Possibly questionable" and "Looks reasonable" instead of "Questionable" and "Good". The coach panel's recent counts say "flagged N times", not "leaks".
- **Is practice working?** First answers to generated scenarios are *new situations* (held out: never seen before); repeated scenarios and practice on your own hands are *familiar*. Improvement is judged on new situations only, earlier versus later half, compared within the same concept and difficulty (Cochran–Mantel–Haenszel), so moving up a level is not mistaken for getting worse. With fewer than 20 new answers it says "still evaluating". Table decisions before and after the first practice are shown separately, as a before-and-after comparison that cannot show cause. Leak practice shows new and familiar scores apart.
- **Faster scenario generation.** The quick screening pass used exact equity enumeration (up to 600,000 evaluations) on flop spots, making it as slow as the full analysis; it now uses Monte Carlo above 20,000. The full analysis that grades a scenario is unchanged. Benchmark (`python -m pokerlab.calibration.bench`, 3 seeds × 21 concept/level cells, measured while the calibration simulation occupied every core, so absolute times are inflated): drawing hands 92 s → 9 s median at Intermediate and 74 s → 9 s at Advanced, "Opponent tendencies" 31 s → 4.4 s at Beginner and 42 s → 6.9 s at Advanced; the sum of the 21 medians fell from 306 s to 91 s, and a few cells were no faster or slightly slower. 58 of 63 seeds produced the same scenario as before; the others produced a different scenario that passes the same full checks (ids are versioned `v3`). Results: `docs/calibration/benchmark.json`.
- **Mobile.** The header now wraps at phone widths (it widened the page to 489 px at 390 px, also in v0.4.4).
- **Data.** No schema change; v0.4.4 profiles load unchanged (verified by opening a profile created with the v0.4.4 server). The leak report gains `evidence`, `design_effect`, `effective_opportunities`, `p_value`, `q_value` per item, `tested`, and a `training` section.

**Limitations (what the coach does not know)**
- **Realisation is a band, not a model.** The 70–110% band is an assumption; PokerLab does not estimate how much equity a hand actually realises by position or hand type.
- **One street at a time.** EVs ignore later betting: implied odds, reverse implied odds and being bet off a hand. Check EV assumes the hand is checked down.
- **The range model is a heuristic.** Preflop "top X%" caps, and postflop "keep the strongest share plus strong draws". It contains no pure bluffs with the weakest hands, which makes calling river bets look worse than against an opponent who bluffs. The tighter/looser check measures sensitivity to the range width, not to its shape.
- **The fold model** (minimum-defence frequency, capped at a pot-sized bet, shifted by observed tendencies) is an assumption, not a measurement; bets over 1.5× the pot are not graded. Measured against PokerLab's opponents it underestimates folds to bets and overestimates folds to raises, so since v0.4.7 a call or fold is never graded down because a fold-model raise scored higher, and a bet is never flagged against checking on the fold model alone. Preflop re-raises and unopened pots use labelled guidelines.
- **Not solver-backed.** Nothing in PokerLab is a game-theory-optimal solution; grades measure agreement with PokerLab's own analysis.
- **Heads-up only.** The coach and the AI assume one opponent. The engine supports more players, but there several short all-in raises that together make a full raise do not reopen the betting (some rulesets say they should).
- **Leak detection inherits the coach's limits.** A supported weakness means "the coach keeps flagging these decisions", not a solver-verified error. The thresholds (10 chances, 3 flags, 15%) are judgement calls. Findings are re-checked after every hand, so one sitting at the threshold can appear by chance on some look (about 17% over 300 hands at exactly 15% in simulation; about 1% at a true 10%). The oracle confirmed only "calling without the odds" as a costly weakness against PokerLab's opponents; "folded with the odds", "missed value", "betting when behind" and "bet sizing" flags were not confirmed either way, and injected tendencies such as bluffing or folding too much did not cost measurable chips against these opponents. Only the most recent 2,000 hands are read. Opponent-level and stack-depth concentrations have no focused scenarios.
- **The oracle is not optimal play either.** It values decisions against PokerLab's own opponents with the player continuing their own policy. Different opponents (or people) could change which tendencies are costly.
- **Scenario generation** is faster at screening but drawing-hand and "Opponent tendencies" scenarios at Intermediate and Advanced can still take several seconds, and about 1 seed in 10 for drawing hands finds no scenario (the app retries with another seed).

**v0.4.6 — Gameplay polish, UX and reliability**

Found by walking the whole workflow in a browser (play → coaching → history → replay → practice → progress) at desktop and phone widths, an automated accessibility scan (axe-core) and profiling.
- **Reviews are never lost.** Dealing the next hand before the post-hand review arrived cancelled it: the coach panel kept showing "Reviewing your decisions…" and the hand never reached skill progress (in a fast browser session, 0 of 9 hands were counted). A late review is now always recorded, and shown unless a newer one replaced it. Regression test included.
- **Reviews twice as fast.** Profiling showed 88% of review time in exact equity enumeration. The enumeration now scores each hand once per runout instead of once per opponent combination, with a heads-up fast path; results are identical (counts and equities on 120 random heads-up and three-way spots, plus the independent brute-force tests). Review latency over 25 seeded hands per level: median 1.46 s → 0.70 s, 90th percentile 2.55 s → 0.88 s, worst 6.3 s → 1.7 s; Advanced opponents act faster too (90th percentile 152 → 107 ms).
- **The total pot is always visible.** While bets are in front of the players (preflop in particular) the table now shows the total committed, the number a call is priced against, next to the gathered pot.
- **Phones.** The hand history no longer overflows the screen at 390 px (its grid column grew to fit the filters), and the header takes two rows instead of four.
- **Accessibility.** Grey helper text raised from 3.2–4.1:1 to at least 5.8:1 contrast (WCAG AA), felt captions from 3.3:1 to 5:1; card groups in the replay and training views have proper group roles; the coach's verdict is announced to screen readers when a review arrives. the practice-history table scrolls by keyboard on phones. axe-core reports no violations on any view at desktop or phone width.
- **Consistent opponent notes.** "Opponent adjustments" quoted the opponent's smoothed estimate ("you bet 13% of the time") beside a table showing 0 of 18; notes now say "It estimates you bet 13% … (seen 0 of 18; reference 34%)".

**v0.4.7 — Poker intelligence and decision quality**

Fixes the three coaching weaknesses v0.4.5's calibration left open, after measuring why
they happened. Details and numbers: [`docs/calibration.md`](docs/calibration.md) §7.
- **Why the fold model misled, measured.** A new diagnostic (`python -m pokerlab.calibration.diagnose`) let the real opponents respond to the coach's candidate bets from real game states. Checked to, they fold to a bet far more often than the minimum-defence model assumes (river 77% measured vs 38% assumed); facing a raise they fold less (turn 35% vs 50%) and continue with stronger hands. So the model made bets look too bad and raises too good.
- **Facing a bet, a call or fold is judged against folding or calling, never against a raise that only the fold model liked.** The raise is still shown, as an option resting on an assumed fold rate. Calls that did not pay were previously flagged as "should have raised" (those calls actually did better than the raise, +5.5 ± 3.0 bb); they are now flagged as calling without the odds, which the oracle confirms (−11.1 ± 1.2 bb, 92% lost chips). A call that is right on pot odds is graded good.
- **Bets are no longer flagged "overaggressive" on the fold model alone** (such flags gained +3.0 ± 2.0 bb when played out); they are at most "close", and the explanation says why. "Missed value" is unchanged and stays confirmed (−1.4 ± 0.8 bb).
- **Folds needing 70%+ equity realisation are judgement calls**, not "folded with the odds".
- **"0%" and "100%" equity claims** now say they are against PokerLab's range estimate (which has no bluffs), so small or likely rather than certain.
- **Results** on the same 11,200 simulated hands: every flag category with a clear verdict points the right way except preflop "too tight" folds by the random player (+4.0 ± 2.4 bb; the oracle assumes the player keeps playing randomly after calling; low confidence, never a leak). Decisions graded good are not worse at any confidence. Leak detection, same statistics: calling station found in 71% of 100-hand samples (was 48%), river station 23% (16%) and the tendency that stops halfway 60% (37%) at 800 hands; precision against oracle-confirmed weaknesses 100%; the baseline player is never reported.
- **Calibration accuracy.** The oracle now tests the comparison each verdict actually made (the analysis records it as `compared`), not the highest-scoring option.
- **Storage guards** (shipped after v0.4.6): calibration runs check free disk space before and during a run, refuse to overlap, clean up interrupted files, and `python -m pokerlab.calibration.housekeeping [--clean]` lists or removes stale caches.
- **Data.** No schema change. Decision analyses gain an optional `compared` field.

**v0.4.8 — Performance analytics**

A **Stats** tab built from the saved hand histories, with every number's uncertainty shown
and nothing called winning or losing that variance could explain. Methods:
`backend/pokerlab/analytics.py`.
- **Win rate with an honest interval.** bb/100 with a 95% Student-t interval. With few hands the per-hand variance blends a prior (10 bb, worth 50 hands) with the sample, because early samples miss the big pots and look far too certain; once there are 10 sessions a session-clustered standard error is also computed and the larger one is used. Below 30 hands there is no interval or verdict. The verdict is *winning* or *losing* only when the interval excludes zero, otherwise "not yet clear", with how many more hands would be needed to show the current rate and how many pin it down to ±10 bb/100.
- **Results over time.** Cumulative result in bb, the all-in adjusted line, and the range a break-even player stays inside 95% of the time (±1.96·σ·√n). Hover for any hand; click to open it in History. Long histories are thinned for drawing but keep every peak and trough; a table view lists recent hands.
- **Luck versus skill.** *All-in adjusted* results replace the outcome of each hand that was all-in before the river with its equity share of the pot at that moment, and the total all-in luck is tested against its own standard deviation. *Earlier versus recent* compares the two halves with Welch intervals for results, adjusted results and the coach's estimate of what mistakes cost, which is far less noisy than results: when it falls significantly that is reported as genuine improvement even while results are still within variance.
- **Starting hands.** All 169 classes in a 13×13 grid (win rate, raw result, times dealt, VPIP). Win rates are shrunk toward your average (empirical Bayes: a class carries half its own weight only after roughly 100–250 hands of it, depending on how much your results swing) and coloured against your average, so a hand dealt three times cannot look like your best or worst; the raw figures are shown beside them.
- **Positions and opponents.** Win rate, interval, VPIP, PFR, went-to-showdown and won-at-showdown on the button and in the big blind, and per opponent level (with whether it was adaptive). Filters: opponent level and the last 100 / 500 / 1,000 hands.
- **Coaching: what a verdict assumes about later streets.** The calibration oracle now also plays every flagged decision on with competent play afterwards (§8 of [`docs/calibration.md`](docs/calibration.md)). With competent play, calls without the odds cost what the coach says (−6.9 ± 0.9 bb vs the coach's −6.2); players who keep calling lose 1.6–1.8× that. The random player's "too tight" preflop folds, open since v0.4.7, are no longer distinguishable from zero (−0.9 ± 1.6 bb), so that category was an artefact of the old oracle. Explanations of flagged calls and folds on the flop and turn now say what they assume about the later streets. No grade changed.
- **Data.** Hand summaries move to format 3 (preflop flags, opponent adaptation, effective stack, all-in equity and adjusted result); older summaries are rebuilt from their stored record the first time they are read. New endpoint `GET /api/profile/analytics`.

**Limitations of the statistics**
- **Heads-up results are very noisy.** A hand's standard deviation is roughly 8–12 bb, so after 1,000 hands a 95% interval is still about ±60 bb/100 wide; most players will see "not yet clear" for a long time, which is correct.
- **Hands are not independent.** Hands in one session share stack depths and an adapting opponent. The clustered standard error accounts for that only once there are 10 sessions; before that the interval may be somewhat too narrow.
- **All-in adjustment covers only all-ins before the river.** Other luck (who hits the flop, coolers that are not all-in) stays in the adjusted line. Preflop equities are Monte Carlo (5,000 trials, about ±1.4 percentage points).
- **Earlier versus recent is one split.** It compares halves rather than modelling a trend, and filters change which hands are halved. Mistake cost measures agreement with PokerLab's coach, not with optimal play.
- **Only the most recent 20,000 saved hands are read**, and the first Stats load after upgrading rebuilds the stored summaries once (about 30 ms per preflop all-in, well under 1 ms for other hands).

**v0.5.0 — AI Simulation Lab**

A **Lab** tab that plays PokerLab's AI strategies against each other over thousands of
hands and reports which is better, by how much, and how sure that is. Methodology,
validation and limitations: [`docs/lab.md`](docs/lab.md); generated numbers:
[`docs/lab/validation.md`](docs/lab/validation.md).
- **Ten strategies, unchanged:** Advanced and Intermediate (adaptive, as at the table, or with adaptation off), Beginner, the v0.1 bot, three fixed styles with leaks (maniac, calling station, rock) and a random player. Pick two for a head-to-head, one to play against itself (a mirror match, whose true result is zero), or three to six for a round robin.
- **Duplicate dealing.** Every deal is played at two tables with the seats swapped, so each strategy gets exactly the other's cards, position and board. Most card luck cancels in the sum; the report says by how much, measured on the same hands (1.0× against a random player up to 5.4× between Intermediate and its non-adaptive twin; a deterministic strategy against itself cancels exactly). Standard (single-table) dealing is available, and a standard run is exactly a duplicate run's first table.
- **Honest statistics.** Win rate in bb/100 with a 95% Student-t interval on button-balanced two-hand units; when a strategy adapts, the session-clustered error is used (hands within a session are not independent), with a warning before the run if there would be fewer than 10 sessions. "A beats B" only when the interval excludes zero. Round robins use Holm-corrected verdicts and a league table of each strategy's average against the field. Validated on mirror matches, whose true result is zero: over 200 seeds per cell the 95% interval covered zero 94–96.5% of the time in seven of eight cells (91.5% for a random player's heavy-tailed results at 400 hands), and the clustered interval for adaptive Intermediate covered 40 of 40.
- **Charts.** A's cumulative result (the duplicate total and each table swinging the other way, with the break-even band), how the estimate and its interval settled as hands accumulated (with the wider interval the same hands would have had unpaired), playing styles (VPIP, PFR, aggression, WTSD, W$SD) and table statistics. Live progress, hands per second, time remaining and a live chart while it runs.
- **Reproducible.** Every session's cards and agent seeds come from the seed, strategies and session index (SHA-512 seeded), so a result does not depend on the machine, the number of worker processes or the order sessions finish in. Each result shows the command that reproduces it exactly: `python -m pokerlab.lab advanced intermediate --hands 10000 --seed 1`. Per-deal results download as CSV.
- **Efficient.** Sessions run in parallel worker processes; finished matchups are cached, so re-runs and round robins that contain an earlier pairing are instant; experiments queue instead of competing for cores; the time estimate uses each strategy's measured cost and then the observed rate. Workers exit if the server dies, and a crashed worker costs only its unfinished sessions, which are re-run with identical results.
- **API:** `GET /api/lab/strategies`, `POST /api/lab/estimate`, `POST/GET /api/lab/experiments`, `GET/DELETE /api/lab/experiments/{id}`, `GET /api/lab/experiments/{id}/deals.csv`.

**Limitations of the lab**
- **The equity-based levels are slow:** Advanced plays about 8 hands per second per core against Intermediate (61 ms per hand for Intermediate against itself), and on a 4-core laptop 4 workers ran only 2.3 times as fast as one, so 10,000 Advanced-versus-Intermediate hands take roughly ten minutes there. The agents were deliberately left unchanged (the live game and the calibration use them). The time estimate uses measured costs and corrects itself from completed runs.
- **Findings at these sample sizes:** Intermediate beats the v0.1 bot (+55, 95% CI +34 to +77 bb/100), Beginner loses to it (−84, −125 to −43), Intermediate's adaptation makes no measurable difference against a copy of itself over 10,000 hands (−0.9, −12.6 to +10.8), and 4,000 hands cannot separate Advanced from Intermediate (+20, −19 to +60).
- **Worker crashes:** during validation one worker died from a segmentation fault inside CPython 3.14.0's garbage collector (no matching CPython report found). The lab now replaces the pool and re-runs the lost sessions with identical results; if workers keep dying, use fewer workers (`POKERLAB_LAB_WORKERS`) or a newer Python.
- **Duplicate helps most when strategies react similarly to the cards;** against a random player it barely helps. The lab reports the reduction rather than assuming it.
- **The result is for this protocol:** fresh stacks every hand, blinds 5/10, alternating button, sessions of a fixed length (adaptive results depend on how long they have to learn).
- **Experiments live in memory** and are lost when the server restarts; any result can be recreated from its configuration. Stopping an experiment lets sessions already running finish in the background.
- **Not optimal play:** results compare PokerLab's strategies with each other and depend on the PokerLab version. Running intervals on the charts are descriptive; only the final interval of a run that was not stopped because of its result has its stated coverage.

## Quick start

Requirements: **Python 3.11+** and **Node.js 20.19+** (CI uses Node 24).

```bash
make install   # creates backend/.venv and installs frontend packages
make dev       # API on :8000 and UI on :5173
```

Then open <http://localhost:5173>.

<details>
<summary>Without make</summary>

```bash
# backend
cd backend
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pokerlab          # http://127.0.0.1:8000

# frontend (second terminal)
cd frontend
npm install
npm run dev                            # http://localhost:5173 (proxies /api to :8000)
```
</details>

Configuration is optional. See [`.env.example`](.env.example). Progress is stored in `backend/data/pokerlab.sqlite3` by default (`POKERLAB_DATA_DIR` or `POKERLAB_DB` to change it); `python -m pokerlab.backup create` takes a verified backup while the server runs, and `restore` puts one back. Deleting the database removes every profile, and the browsers that still hold progress offer to save it again.

### Running it for other people

One Docker image serves the API and the built app from a single origin; Docker Compose puts Caddy (automatic HTTPS) in front of it and adds daily verified backups:

```bash
cp deploy/public.env.example deploy/pokerlab.env   # set POKERLAB_DOMAIN
docker compose --env-file deploy/pokerlab.env up -d --build
```

Read [`docs/deployment.md`](docs/deployment.md) first. The server must run as a single process. That page also covers the isolation between users, the resource limits, the security headers, backups and restoring, load-test results, and hosting.

## Testing

```bash
make test      # pytest + vitest
make lint      # ruff + TypeScript
```

- **Validation (v0.4.1):** `tests/reference.py` is an independent poker reference (a naive ranker and plain enumeration on card strings, no PokerLab code). The evaluator is checked against it on random seven-card hands, exact equity on two- and three-way spots with ties, and Monte Carlo error bars for calibration (95% intervals cover the exact value about 95% of the time over 300 seeds) and square-root convergence. Coaching numbers are checked against values derived by hand (a board that plays for everyone gives exactly 50% and EV(call) = +115 chips; the nuts give +430), together with the robustness and confidence rules, short-blind pot odds, and range-robust training answers.
- **Backend (pytest, 450+ tests):** progress storage (survives restarts, only key hashes stored, idempotent unions, an interrupted batch writes nothing, profile isolation, quotas, corrupt or newer databases left untouched and reported, per-record validation over HTTP, games unaffected when storage is down), training (semi-bluff scenarios, practice verdicts identical to the review's, every concept generated at its difficulty margin, deterministic ids, no verdicts before answering, tendencies that change the answer, practice spots), coaching (grades against exact pot-odds cases, the documented EV formulas, the capped fold model, no optimality claims, reviews unchanged by the opponent's hidden cards and by the run-out, reproducible analyses, fuzzed random spots), deck and evaluator correctness (including exhaustive five-card frequencies), opponent modelling (statistics from public events only, shrinkage and minimum samples, decay, bounded adjustments, decisions unchanged by the human's hidden cards, legal play against every style, paired comparisons), difficulty levels (decisions that differ for stated reasons, decisions independent of the human's hidden cards, legality at every level, stronger levels beating Beginner, the expected-value formula), live all-in equity, the equity agent (exact pot-odds boundaries, legality, range estimates, a duplicate match against a random player), equity (exact results against an independent brute force, Monte Carlo accuracy within its standard error, overlapping ranges, reproducible seeds), range parsing, betting rules, illegal actions, side pots and odd chips, short-stack edge cases, AI legality, sessions, API robustness (locking, seeds, eviction), and full games played over HTTP. Randomized fuzz tests play thousands of 2–6 player hands and check chip conservation after every action.
- **Frontend (Vitest + Testing Library):** progress storage and sync (v0.3 migration with backup, migration that cannot be written, quarantine of unreadable data, two tabs merging, reset epochs, trimming that keeps unsynced records, storage-full reporting, linking, offline queueing, pulling from another device, refused records, resuming an interrupted upload, unknown keys, import and export), personalised learning (the skill model's posterior and intervals, promotion only on solid evidence, spaced-repetition scheduling and graduation, recommendations, mistake guides, the dashboard, persistence across reloads), training (feedback, retries not counted, difficulty and concept requests, table shortcuts blocked while training), the coach panel and the progress store (recommendations, leaks, trends, malformed storage), difficulty selection and the adaptation toggle, the tendencies panel, the equity panel (live and review modes, reveal timing, percentage formatting), betting controls, seats and hidden cards, sizing helpers, animations, accessibility (focus, dialogs, announcements), connection failures and keyboard shortcuts, the sound engine (against a fake AudioContext) and event-to-sound timing, saved settings, and app flows with a mocked API (deal → act → showdown → next hand, errors, game over).
- **Leak detection (v0.4.4):** `tests/test_leaks.py` checks the Wilson and two-proportion values against hand computations, small samples (a 75% rate from 4 chances is not a leak; 3 of 40 is normal variation), insufficient data, opportunities limited to where a leak can happen, low-confidence and range-dependent flags reported as uncertain, contradictory tags ignored, mixed pot-odds errors, strengths (guideline decisions never make one), identical reports for won, lost and hidden-card variants of the same hands, no opponent cards in the report, concentration by street and opponent level, trends and practice tracking that need significance, focused scenarios (river and large bets, reproducible ids, unchanged unfocused ids), the cached endpoint, the v0.4.3 summary migration, and resets. Frontend tests cover the dashboard section, the history links, the shared hook (reset, profile switch, errors), answer validation, recommendations, and the full Progress → hand → decision → practice → tracking workflow with a mocked API.
- **Calibration (v0.4.5):** `tests/test_calibration.py` checks the oracle against a hand-computed river call (calling 200 with no equity costs exactly 200), that simulated policies label their injected deviations and use only visible information, a short session through the real pipeline (reproducible), and synthetic streams with the requested rate. `tests/test_leaks.py` checks the exact binomial tails and Clopper–Pearson bounds against direct summation, Fisher tests against hypergeometric sums, Benjamini–Hochberg/Yekutieli on textbook examples, the design effect, clustered decisions counting for less, a low rate being a strength rather than a "possible" weakness, and multiple-testing behaviour. `tests/test_coach_audit.py` compares pot odds, river equity (against `tests/reference.py`), raise accounting with chips already in, a shove capped by a short stack, all-in calls, grade thresholds, hedged labels, the fold realisation rule and independence from undealt cards with values derived by hand. `tests/test_training_eval.py` checks the evaluation against simulated learners: a memoriser (no credit), a genuine learner, a difficulty change (no false decline), no change, and a hand-computed CMH statistic. The full calibration (`python -m pokerlab.calibration`, ~2 h on 8 cores) is not part of `pytest`.
- **Simulation Lab (v0.5.0):** `tests/test_lab.py` checks the t distribution against tables, Holm and Welch–Satterthwaite on textbook cases, interval coverage on skewed synthetic results, that the clustered error restores coverage when sessions drift (the naive interval does not), that duplicate dealing gives each seat identical cards, button and board at both tables, that a deterministic strategy against itself cancels exactly, that results are identical whatever the session order or number of worker processes, that a standard run equals a duplicate run's first table, that mirror matches cover zero about 95% of the time (40 seeds, both dealing modes), that duplicate and standard estimates agree, round-robin antisymmetry, the job queue (cache reuse across experiments, cancellation keeping finished sessions and never caching partial results, the queue limit, failures), the API (validation, polling, CSV totals that match the estimate) and the CLI, and that worker processes exit when the server is killed. `python -m pokerlab.lab.validate` reproduces the larger validation in [`docs/lab/validation.md`](docs/lab/validation.md). Frontend tests cover the setup (families, mirror matches, round robins, estimates, the session warning, server validation messages), live progress and stopping, finished head-to-heads, round-robin league and matrix, and lost or unreachable servers, against reports generated by the real backend.
- **CI:** GitHub Actions runs lint, tests and a production build on every push and pull request (Python 3.11–3.13).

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
│   ├── difficulty.py Beginner / Intermediate / Advanced profiles, make_agent()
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
└── api/              FastAPI app, schemas, session store

frontend/src/
├── hooks/usePokerGame.ts   API calls + step-by-step animation playback
├── hooks/useGameSounds.ts  plays table sounds from the same event stream
├── components/             Table, Seat, PlayingCard, ChipStack, ChipFlights, ActionBar, HandLog, SettingsMenu, modals,
│                           EquityPanel, TendenciesPanel, CoachPanel, DecisionDetail, TrainingView, ProgressDashboard, SkillMeter,
│                           HistoryView, HandReplayer, LeakPanel, AnalyticsView, LabView, LabResults, LabCharts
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
| `POST` | `/api/sessions` | Create a match (`starting_stack`, `small_blind`, `big_blind`, `player_name`, `difficulty` = `beginner`\|`intermediate`\|`advanced`, `adaptive`; `seed` only when the server sets `POKERLAB_ALLOW_SEED`) |
| `GET` | `/api/sessions/{id}` | Current state (from the human's point of view) |
| `POST` | `/api/sessions/{id}/hands` | Deal the next hand |
| `POST` | `/api/sessions/{id}/actions` | `{"action": "fold"\|"check"\|"call"\|"bet"\|"raise"\|"all_in", "amount"?: raise-to total}` |
| `GET` | `/api/sessions/{id}/hands/{n}/review` | Coaching review of the latest finished hand (`404` while it is in progress) |
| `GET` | `/api/training/scenario` | `?difficulty=beginner\|intermediate\|advanced&concept=pot_odds\|draws\|value_betting\|bluffing\|bet_sizing\|preflop\|reads&seed?&focus?=large_bets\|river` → a scenario (no answers included) |
| `POST` | `/api/training/practice` | `{"spot": {...}, "difficulty"?, "chosen"?}` → a scenario from a reviewed decision |
| `POST` | `/api/training/answer` | `{"id", "choice"}` → grade, explanation and every alternative compared |
| `DELETE` | `/api/sessions/{id}` | End a match |
| `POST` | `/api/profiles` | `{"name"?}` → a new progress profile and its secret `key` (returned once) |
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
| `GET` | `/api/lab/experiments` | This client's recent experiments (in memory until the server restarts; one queued or running per client, `429` for a second) |
| `GET` / `DELETE` | `/api/lab/experiments/{id}` | Progress, live data and, when finished, the full report; stop it (finished sessions are kept) |
| `GET` | `/api/lab/experiments/{id}/deals.csv` | Every deal's result for strategy A at each table, in bb |
| `GET` | `/api/sessions/{id}/hands/{n}/record` | The hand-history record of a recently finished hand (public information only) |
| `POST` | `/api/equity` | `{"players": ["AhKh", "QQ+,AKs"], "board"?, "dead"?, "iterations"?, "seed"?}` → equity, win, tie and standard error per player |

Each response includes `steps`: one event plus a state snapshot for every change, which the UI replays to drive its animations. Showdown events list each player's best five cards (`best`), and `pot_awarded` events list the winning cards (`cards`).

Illegal actions return `400` with an explanation. Out-of-turn or out-of-state requests return `409`. Interactive docs are served at `/docs`. With `POKERLAB_STATIC_DIR` set (as in the Docker image), the same server also serves the built frontend at `/`.

## Roadmap

- **v0.2 — Visual polish:** v0.2.1 visual redesign, v0.2.2 animations, v0.2.3 sound and themes, and v0.2.4 stability and accessibility (done).
- **v0.3 — Smarter AI and training:** v0.3.1 equity engine, v0.3.2 equity-driven opponent with equity review, v0.3.3 difficulty levels and live all-in equity, v0.3.4 adaptive opponent, v0.3.5 coaching and decision feedback, v0.3.6 interactive training mode, v0.3.7 personalised learning and skill assessment (done).
- **v0.4 — Platform:** v0.4.0 reliable progress persistence, v0.4.1 strategy validation and coaching accuracy, v0.4.2 coaching quality and explainability, v0.4.3 hand history, replay and decision analysis, v0.4.4 personalised leak detection and adaptive training, v0.4.5 coaching calibration and statistical reliability, v0.4.6 gameplay polish, UX and reliability, v0.4.7 poker intelligence and decision quality, v0.4.8 performance analytics (done).
- **v0.5 — Simulation and research:** v0.5.0 AI Simulation Lab (in review).
- **Later:** multiplayer, tournaments, Omaha / Stud / Draw, CFR agents, reinforcement learning, strategy dashboards.

## Security and privacy

- Progress contains poker statistics and an optional profile name, nothing else. It is stored on your own PokerLab server and in your browser; nothing is sent to third parties.
- **Games and experiments are private to the browser that started them.** Ownership comes from an anonymous client key (a random 256-bit value in the browser's local storage, sent only in the `X-PokerLab-Client` header, never in a URL, never logged; the server keeps only its SHA-256 hash). Anyone else's request for that game or experiment, including reviews, hand records, cancelling, deleting and CSV exports, gets `404`. Each browser may hold 5 games (a sixth replaces its own least recently used one) and one queued or running experiment; a full server refuses new games (`503`) rather than ending someone's live game. Anyone can make up a new key, so this is isolation between users, not protection against abuse: that is the job of the per-IP rate limits (`POKERLAB_RATE_LIMIT=1`, see [`docs/deployment.md`](docs/deployment.md)).
- A profile key is a bearer secret: anyone with it, and access to the same server, can read and change that profile. It is kept in the browser's local storage, shown only on request, sent only in the `Authorization` header (never in URLs, so it does not appear in server logs), and stored on the server only as a SHA-256 hash.
- The API checks every record, caps request sizes and the number of records per profile, and allows browser requests only from the configured origins (`POKERLAB_CORS_ORIGINS`).
- There are no user accounts or passwords. A public server needs HTTPS in front of it, the settings in [`deploy/public.env.example`](deploy/public.env.example), and a single server process (games and experiments live in its memory); the Compose setup provides all three, see [`docs/deployment.md`](docs/deployment.md).
- Every response carries a strict Content Security Policy (scripts, styles and requests only from the site itself) and the usual hardening headers; unexpected errors return no internals.

## License

MIT
