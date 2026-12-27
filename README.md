# PokerLab

**How do you tell whether one decision-making strategy is better than another when luck
dominates the results, and how do you build a better one?** PokerLab studies that question
in heads-up No-Limit Texas Hold'em: hidden information, an opponent who reacts, and a result
per hand that is mostly noise. It has a tested rules engine, opponents built in different
ways, a simulation lab that measures them as designed experiments, and a table where you can
play them yourself.

> Virtual chips only. PokerLab does not involve real-money gambling.

![A hand in progress: the table, the betting controls, the coach and the player's tendencies](docs/screenshot.jpg)

## The approach

| Question | Method | Kind of answer |
|---|---|---|
| Which strategy wins, and by how much? | Simulation with duplicate deals, confidence intervals, correction for multiple comparisons | Statistical estimate |
| How far is a strategy from perfect play? | Best response over the whole game tree (Kuhn poker, a three-card game) | Exact |
| How do you learn a strategy without a teacher? | Counterfactual regret minimisation (CFR) by self-play | Exact check in Kuhn poker; estimate in Hold'em |
| How often does this hand win? | Every possible deal when there are few enough, otherwise random sampling with its standard error | Exact or estimate, labelled |
| Was this decision good? | Expected value of each option against an assumed range of hands, using only what was known at the time | Heuristic |
| What can be learned about one player? | Bayesian estimates from public actions, held back until there is enough evidence | Statistical estimate feeding heuristic adjustments |

**What PokerLab does not claim.** Nothing here plays optimal Hold'em. The coach's verdicts
depend on its assumptions about the opponent's hands. When the evidence is not enough, the
answer shown is "not clear yet".

## Results

Big blinds won per 100 hands (bb/100), with 95% intervals. Seeds were new and the number of
hands was fixed before each run.

| Matchup | bb/100 | Hands |
|---|---|---|
| Expert (self-play CFR) against Advanced, 100 big blinds deep | +22.6 (+6.1 to +39.1) | 20,000 |
| the same, 20 deep | +13.6 (+2.8 to +24.4) | 10,000 |
| the same, 50 deep | +11.4 (−6.1 to +28.9), **not established** | 10,000 |
| the same, 200 deep | +71.9 (+32.3 to +111.4) | 10,000 |
| Expert against Intermediate | +33.4 (+20.1 to +46.8) | 20,000 |
| Advanced against Intermediate | +51.0 (+31.4 to +70.7) | 10,000 |

* **Harder to beat is not the same as better at punishing mistakes.** Expert plays everyone
  alike and wins about half as much as Advanced from a player who calls too much (+276
  against +560).
* **Sample size decides what can be said.** After 4,000 hands Advanced and Intermediate could
  not be separated (+20, −19 to +60). A separate run of 10,000 hands could separate them.
* **Beating one opponent proves little.** An early Expert beat Advanced but barely beat a
  player who acts at random, because it called absurd raises. Testing odd opponents found it.
* **In Kuhn poker, where the error can be computed exactly,** CFR+ gets within 0.00009 of
  perfect play (exploitability, in antes per hand) after 1,000 iterations, and plain CFR
  within 0.007.

All matchups, what was tried and what failed: [`docs/opponents.md`](docs/opponents.md) and
[`docs/cfr.md`](docs/cfr.md).

## Run it

You need **Python 3.11+** and **Node.js 20.19+** (CI uses Node 24).

```bash
git clone https://github.com/willwang0928/PokerLab.git && cd PokerLab
make install   # creates backend/.venv and installs the frontend packages
make dev       # API on :8000, app on :5173
```

Open <http://localhost:5173>. There is no public server yet.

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

**On a Mac**, `make app` installs PokerLab as an ordinary app that opens from Applications
or the Dock, without a terminal: [`docs/mac-app.md`](docs/mac-app.md).

Settings are optional ([`.env.example`](.env.example)). Progress is saved in
`backend/data/pokerlab.sqlite3`.

## How to play

1. **Take a seat** on the main menu, or first choose the opponent, stack and blinds.
   Beginner calls too much; Intermediate weighs its odds; Advanced also sizes its bets
   and adapts to you, starting from what your saved hands already show; Expert plays a strategy it learned from millions of hands against itself
   ([how, and how strong](docs/opponents.md)).
2. You and the opponent each get two private cards. Five shared cards follow: three (the
   flop), one (the turn), one (the river), with a round of betting before the flop and
   after each. The best five-card hand wins, or the last player who has not folded.
3. On your turn fold (`F`), check or call (`C`), or bet or raise (`R`). `Space` deals the
   next hand.
4. After the hand, read the **Coach** panel. "Show the maths" adds the numbers.
5. Quit whenever you like. The menu offers to continue the match from its last finished hand.

The other tabs: **Train** (practice questions by topic and level), **History** (replay any
saved hand), **Progress** (skills, recurring mistakes, what to practise), **Stats** (your
win rate with its uncertainty, and luck separated from skill), and **Lab**.

## The Simulation Lab

![A finished experiment: Intermediate beats Maniac by 248 bb/100, 95% interval 188 to 309](docs/screenshot-lab.jpg)

Poker results are so noisy that a naive answer
needs an enormous number of hands. The Lab treats it as a designed experiment. Win rates
are in big blinds per 100 hands (bb/100).

**Design**

* **Duplicate dealing.** Every deal is played twice with the seats swapped, so each
  strategy gets the other's cards, position and board. Much of the card luck cancels.
  Measured on the same hands, this was worth 1.0 to 4.9 times as many ordinary hands: a
  lot for similar strategies, nothing against a random player.
* **Fixed in advance.** Strategies, hands and seed are chosen before the run. The same
  configuration gives the same numbers on any machine and any number of processes.
* **Fresh sessions.** Strategies that learn start again every session (200 deals by
  default).

**Statistics**

* The observation is a balanced pair of hands, with a Student-t 95% interval on the mean.
* When a strategy learns, hands within a session are not independent, so the standard
  error is also computed between sessions and the larger one is used.
* "A beats B" only if the interval excludes zero. Tables of three to six strategies are
  corrected for multiple comparisons (Holm).
* A run that was stopped, by you or by a server's time limit, gets **no verdict**: its
  sample was not fixed in advance.

**Validation.** A strategy playing itself has a true result of exactly zero, so about 95%
of its 95% intervals should contain zero. Over 200 repeated runs per case, 94.0–96.5% did
in seven of eight cases. The eighth, a random player with duplicate dealing, reached 91.5%:
its results have heavy tails, and the runs were short. For a learning strategy all 40 of
40 did, which suggests a cautious interval but is a small check. Duplicate and ordinary
dealing agreed with each other within about one standard error.

**Limits.** Results hold for this protocol (two players, equal fresh stacks) and these
strategies. They say nothing about optimal play or strong human players. How far Expert is
from an equilibrium of Hold'em has not been measured.

## Repeat the experiments

Each command prints a report. The same version, configuration and seed give the same numbers
on any machine.

```bash
cd backend
.venv/bin/python -m pokerlab.lab intermediate basic --hands 4000 --seed 1     # one experiment, a few minutes
.venv/bin/python -m pokerlab.lab expert advanced --hands 20000 --seed 601     # the main Expert result
.venv/bin/python -m pokerlab.lab.validate                                     # the statistics themselves, about 30 min
```

Advanced is slow to simulate: about 8 hands a second per processor core. Learning Expert's
strategy again takes about 40 minutes ([`research/blueprint`](research/blueprint/README.md)).

Full methodology: [`docs/lab.md`](docs/lab.md). Generated validation tables:
[`docs/lab/validation.md`](docs/lab/validation.md). The coach has its own study, which
tests its verdicts by simulation: [`docs/calibration.md`](docs/calibration.md).

## Put it on a server

One script deploys PokerLab with Docker, HTTPS, a password for a private test phase, daily
verified backups, rollback and monitoring. [`docs/operations.md`](docs/operations.md) has
the steps, [`docs/deployment.md`](docs/deployment.md) the design, limits, load test and
hosting comparison. Students can host it for $0:
[`docs/azure-students.md`](docs/azure-students.md). It has been rehearsed in a virtual machine, not yet on a rented server.

## Documentation

| | |
|---|---|
| [`docs/opponents.md`](docs/opponents.md) | The opponents: methods, benchmarks, what was tried, how they adapt, limits |
| [`docs/lab.md`](docs/lab.md) | Simulation Lab: protocol, statistics, validation, limitations |
| [`docs/decision-data.md`](docs/decision-data.md) | Decision log: what is recorded, reliability, export, training and evaluation data |
| [`docs/cfr.md`](docs/cfr.md) | Game theory research: Kuhn poker and counterfactual regret minimisation |
| [`docs/kuhn.md`](docs/kuhn.md) | Playing, training and comparing Kuhn poker agents: method, results, limits |
| [`docs/status.md`](docs/status.md) | Finished milestones, findings and next steps |
| [`docs/calibration.md`](docs/calibration.md) | How the coach's verdicts and leak detection were tested |
| [`docs/mac-app.md`](docs/mac-app.md) | The Mac app: installing, updating, where progress is kept |
| [`docs/operations.md`](docs/operations.md) | Server setup, updates, rollback, monitoring, backups |
| [`docs/deployment.md`](docs/deployment.md) | Isolation, limits, security, performance, hosting |
| [`docs/development.md`](docs/development.md) | Code structure, API, tests |
| [`CHANGELOG.md`](CHANGELOG.md) | Every version, with details and measurements |

**Tests:** `make test` and `make lint`. CI runs them on Python 3.11–3.13, builds the Docker
image, deploys and checks the password-protected stack, and builds and opens the Mac app on
every push.

## Status

Finished and stable; no further development is planned for now. Nothing is hosted publicly.
Final state, known limits and ideas for later: [`docs/status.md`](docs/status.md).

## Security and privacy

- Progress contains poker statistics and an optional profile name, nothing else. It is stored on the PokerLab server you use and in your browser; nothing is sent to third parties. The server log records client addresses and request lines, and a shared server keeps only the most recent log files.
- **Games and experiments are private to the browser that started them.** Ownership comes from an anonymous client key (a random 256-bit value in the browser's local storage, sent only in the `X-PokerLab-Client` header, never in a URL, never logged; the server keeps only its SHA-256 hash). Anyone else's request for that game or experiment, including reviews, hand records, cancelling, deleting and CSV exports, gets `404`. Each browser may hold 5 games (a sixth replaces its own least recently used one) and one queued or running experiment; a full server refuses new games (`503`) rather than ending someone's live game. Anyone can make up a new key, so this is isolation between users, not protection against abuse: that is the job of the per-IP rate limits (`POKERLAB_RATE_LIMIT=1`, see [`docs/deployment.md`](docs/deployment.md)).
- A profile key is a bearer secret: anyone with it, and access to the same server, can read and change that profile. It is kept in the browser's local storage, shown only on request, sent only in the `Authorization` header (never in URLs, so it does not appear in server logs), and stored on the server only as a SHA-256 hash.
- The API checks every record, caps request sizes and the number of records per profile, and allows browser requests only from the configured origins (`POKERLAB_CORS_ORIGINS`).
- There are no user accounts or passwords. A public server needs HTTPS in front of it, the settings in [`deploy/public.env.example`](deploy/public.env.example), and a single server process (games and experiments live in its memory); the Compose setup provides all three, see [`docs/deployment.md`](docs/deployment.md).
- Every response carries a strict Content Security Policy (scripts, styles and requests only from the site itself) and the usual hardening headers; unexpected errors return no internals.

## License

MIT
