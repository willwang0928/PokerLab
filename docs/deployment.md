# Running PokerLab for other people

PokerLab runs on your own machine with no configuration. This page covers what changes
when a server is shared: how users are kept apart, what limits protect the server, and
the settings a public deployment needs. Hosting itself (a machine, TLS, backups,
packaging) is not covered yet.

## The architecture imposes one process

Live games and Lab experiments are held **in the server process's memory**: the
opponent's state, the deck, the coach's notes, running simulations, and the per-IP rate
counters. Consequences:

* **Run exactly one server process** (one uvicorn worker; `python -m pokerlab` does). With
  several processes, or several machines behind a load balancer, a player's requests could
  reach a process that does not hold their game: it would answer "game not found", the Lab
  would lose track of experiments, and each process would count rate limits separately.
  Do not use `uvicorn --workers N` with N > 1, gunicorn with several workers, or more than
  one instance on a hosting platform.
* **A restart ends every live game and experiment.** Players see that the game expired and
  can start another; Lab results can be recreated exactly from their configuration (the
  same seed gives the same result). Learning progress is not affected: it is in SQLite and
  in each player's browser.
* One process still serves many players at once (a thread pool), and Lab simulations run
  in separate worker processes. Moving games out of memory (to support several processes)
  is a larger change and not needed at this scale.

## How users are kept apart

There are no accounts. Each browser creates a random 256-bit **client key** on first visit,
keeps it in local storage and sends it in the `X-PokerLab-Client` header with every
request. Games and experiments belong to the key that created them (the server keeps only
its SHA-256 hash); any other client asking for them gets `404`, as if they did not exist.
This covers every endpoint: playing, reviews, hand records, deleting a game, listing,
opening, stopping and exporting experiments.

The key is a credential. It is only ever sent in a header, never in a URL, never written
to logs, and never included in an error message. Clearing the browser's site data loses
it, along with access to that browser's running games and experiments (as after a
restart). Anyone can make up a new key, so keys isolate users from one another; they do
not stop abuse. The rate limits below do that.

Learning progress uses a separate key (`Authorization: Bearer`, see the README), stored
in SQLite.

## Limits

| What | Limit | Setting |
|---|---|---|
| Games per browser | 5. A sixth replaces that browser's least recently used game | – |
| Games on the server | 500. When full, a finished game or one idle for 30 min makes room; otherwise new games get `503` (a live game is never ended for someone else) | – |
| Idle game | expires after 2 h | – |
| Experiments per browser | 1 queued or running (`429` for a second) | – |
| Experiments on the server | 8 queued or running (`429` when full); one runs at a time | – |
| Estimated run time | refused up front if the estimate exceeds the budget (`422`) | `POKERLAB_LAB_MAX_SECONDS` (unset: no limit) |
| Actual run time | a running experiment is stopped, its workers terminated, its finished sessions reported | `POKERLAB_LAB_MAX_RUNTIME` (default 2 × the budget; unset: no limit) |
| Finished experiments kept | 10 per browser, at most 200 in total | – |
| Lab worker processes | | `POKERLAB_LAB_WORKERS` (default CPU count − 1, at most 6) |
| Lab worker priority | workers run at lower CPU priority (`nice` +10), so games and reviews come first | `POKERLAB_LAB_NICE` (0 to disable) |
| Requests per IP | see below; `429` with `Retry-After` | `POKERLAB_RATE_LIMIT=1` (off by default) |
| The Lab itself | can be switched off (`503` on its endpoints) | `POKERLAB_LAB_ENABLED=0` |

**Estimated versus actual time.** The budget is checked against the Lab's *estimate*: a
cost model of each strategy, corrected by the run times this server has observed. An
estimate can be wrong (an unusual pairing, a slower or busier machine). The run-time
limit is the guarantee: it measures wall-clock time from the moment the experiment
starts. When it is reached, the worker processes are terminated at once, so no session
keeps running in the background. Only complete sessions count; killed ones are
discarded. Because every session is deterministic, stopping never changes any result
that is reported, cached, or computed later. Sessions run inside the server process
(`POKERLAB_LAB_WORKERS=0`) cannot be interrupted, so a public server should use at least
one worker process.

**History can be dropped early on a busy server.** Each browser keeps its last 10 finished
experiments, but the server keeps at most 200 finished experiments in total, oldest
dropped first. With many active users, an experiment can therefore disappear before its
owner has 10 newer ones. Its result can be recreated from its configuration.

**Shared cache.** Finished matchups are cached for everyone: a matchup's result depends only
on its configuration and the PokerLab version, so a cached result is exactly what a new run
would give. It carries nothing about who ran it, and is copied in and out, so no
experiment can change another's result.

### Rate limits (per client IP, when enabled)

| Requests | Limit |
|---|---|
| New games | 20 / min |
| Playing (state, deal, act, delete) | 300 / min |
| Post-hand review and hand record | 60 / min |
| Training scenarios and answers | 60 / min |
| Equity calculator | 30 / min |
| Lab: submit | 6 / min |
| Lab: status, list, estimate, CSV | 300 / min |
| New progress profiles | 10 / hour |
| Other progress requests | 300 / min |

These are fixed windows held in memory, at most 20,000 counters (expired ones are removed;
under a flood of distinct addresses the oldest are forgotten early rather than letting
memory grow). Edit `DEFAULT_RULES` in `backend/pokerlab/api/ratelimit.py` to change them.

**Client addresses behind a proxy.** The limiter uses only the connection address uvicorn
reports, and never reads `X-Forwarded-For` itself (any client can send that header).
uvicorn replaces the connection address with the forwarded one only for connections from
addresses in `FORWARDED_ALLOW_IPS` (default `127.0.0.1`): correct for a reverse proxy on
the same machine. If the proxy runs elsewhere, set `FORWARDED_ALLOW_IPS` to its address,
never `*`. Without a proxy, nothing needs setting, and forwarded headers from clients are
ignored. Every client behind one proxy that does *not* forward addresses shares one limit.

## Public settings

A starting point is [`deploy/public.env.example`](../deploy/public.env.example):

```sh
POKERLAB_HOST=127.0.0.1          # behind a reverse proxy on the same machine
POKERLAB_PORT=8000
POKERLAB_CORS_ORIGINS=https://pokerlab.example.org
POKERLAB_ALLOW_SEED=             # never on a public server (a seed reveals the cards)
POKERLAB_DATA_DIR=/var/lib/pokerlab
POKERLAB_RATE_LIMIT=1
POKERLAB_LAB_ENABLED=1
POKERLAB_LAB_WORKERS=1
POKERLAB_LAB_MAX_SECONDS=600     # 10 minutes estimated
POKERLAB_LAB_MAX_RUNTIME=1200    # 20 minutes actual
```

Run one process: `python -m pokerlab`.

## Not covered yet

* HTTPS, a reverse proxy and security headers; serving the built frontend from the same
  origin.
* Backups of the SQLite file, and restoring them.
* Packaging (a container image) and a hosting provider.
* Load testing: how many simultaneous players one process handles before reviews become
  slow (each review costs 0.5–1.2 s of CPU).
