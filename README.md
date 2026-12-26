# PokerLab

**Play heads-up poker against a computer opponent, learn from an honest coach, and run
statistical experiments on poker strategies.** PokerLab is a web application: a Python
game engine, AI agents and statistics behind a React interface.

> Virtual chips only. PokerLab does not involve real-money gambling.

![A hand in progress: the table, the betting controls, the coach and the player's tendencies](docs/screenshot.jpg)

## What it is for

* **Playing.** Two-player No-Limit Texas Hold'em with complete betting rules, against
  opponents at three levels. They never see your cards, and two of the levels adapt to how
  you play.
* **Learning.** After each hand a coach reviews your decisions using only what you could
  see at the time. Training puts you in constructed situations; saved hands show recurring
  mistakes.
* **Research.** The Simulation Lab plays strategies against each other over thousands of
  hands and reports which is better, by how much, and how certain that is.

PokerLab does not compute optimal ("solver") play and never claims to. Its coach compares
options under stated assumptions, and its statistics say "not clear yet" when that is the
truth.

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
   and adapts to you; Expert plays a strategy it learned from millions of hands against itself
   ([how, and how strong](docs/opponents.md)).
2. You and the opponent each get two private cards. Five shared cards follow: three (the
   flop), one (the turn), one (the river), with a round of betting before the flop and
   after each. The best five-card hand wins, or the last player who has not folded.
3. On your turn fold (`F`), check or call (`C`), or bet or raise (`R`). `Space` deals the
   next hand.
4. After the hand, read the **Coach** panel. "Show the maths" adds the numbers.

The other tabs: **Train** (practice questions by topic and level), **History** (replay any
saved hand), **Progress** (skills, recurring mistakes, what to practise), **Stats** (your
win rate with its uncertainty, and luck separated from skill), and **Lab**.

## The Simulation Lab

![A finished experiment: Intermediate beats Maniac by 248 bb/100, 95% interval 188 to 309](docs/screenshot-lab.jpg)

*Is strategy A better than strategy B?* Poker results are so noisy that a naive answer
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

**What it found.** Intermediate beats the original rule-based bot by 55 bb/100 (95%
interval 34 to 77) over 4,000 hands. Over 4,000 hands it could *not* separate Advanced
from Intermediate (+20, −19 to +60).

**Limits.** Results hold for this protocol (two players, equal fresh stacks) and these
strategies; they say nothing about optimal play. The stronger strategies are slow: about 8
hands a second per processor core for Advanced against Intermediate.

```bash
cd backend
.venv/bin/python -m pokerlab.lab intermediate basic --hands 4000 --seed 1   # one experiment
.venv/bin/python -m pokerlab.lab.validate                                   # the validation (about 30 min)
```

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

## Status and roadmap

v0.5.0 (the Simulation Lab and everything needed to host PokerLab) is in final
preparation. Next is a private staging server, then a public one. Later ideas:
multiplayer, tournaments, other variants, and agents based on CFR or reinforcement
learning.

## Security and privacy

- Progress contains poker statistics and an optional profile name, nothing else. It is stored on the PokerLab server you use and in your browser; nothing is sent to third parties. The server log records client addresses and request lines, and a shared server keeps only the most recent log files.
- **Games and experiments are private to the browser that started them.** Ownership comes from an anonymous client key (a random 256-bit value in the browser's local storage, sent only in the `X-PokerLab-Client` header, never in a URL, never logged; the server keeps only its SHA-256 hash). Anyone else's request for that game or experiment, including reviews, hand records, cancelling, deleting and CSV exports, gets `404`. Each browser may hold 5 games (a sixth replaces its own least recently used one) and one queued or running experiment; a full server refuses new games (`503`) rather than ending someone's live game. Anyone can make up a new key, so this is isolation between users, not protection against abuse: that is the job of the per-IP rate limits (`POKERLAB_RATE_LIMIT=1`, see [`docs/deployment.md`](docs/deployment.md)).
- A profile key is a bearer secret: anyone with it, and access to the same server, can read and change that profile. It is kept in the browser's local storage, shown only on request, sent only in the `Authorization` header (never in URLs, so it does not appear in server logs), and stored on the server only as a SHA-256 hash.
- The API checks every record, caps request sizes and the number of records per profile, and allows browser requests only from the configured origins (`POKERLAB_CORS_ORIGINS`).
- There are no user accounts or passwords. A public server needs HTTPS in front of it, the settings in [`deploy/public.env.example`](deploy/public.env.example), and a single server process (games and experiments live in its memory); the Compose setup provides all three, see [`docs/deployment.md`](docs/deployment.md).
- Every response carries a strict Content Security Policy (scripts, styles and requests only from the site itself) and the usual hardening headers; unexpected errors return no internals.

## License

MIT
