# Running PokerLab for other people

PokerLab runs on your own machine with no configuration. This page covers what changes
when a server is shared: how users are kept apart, what limits protect the server, how
it is packaged (one Docker image, Caddy for HTTPS, automatic backups), how it performs
under load, and where to host it. **Step-by-step instructions** (server setup, staging
password, updates, rollback, monitoring, restoring) are in
[`operations.md`](operations.md).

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
* **A restart ends every live game and interrupts experiments.** Players see that the game
  expired and can start another; an interrupted experiment can be resumed with the same result,
  unless the restart installed another version. Learning progress is not affected: it is in SQLite and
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

Learning progress uses a separate key (`Authorization: Bearer`, see
[Security and privacy](../README.md#security-and-privacy)), stored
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

The setup form starts from an experiment that fits the budget (with the public settings,
Advanced against Intermediate over 4,000 hands instead of 10,000). An experiment stopped
by the time limit is reported without a verdict; see "Stopped experiments" in
[`lab.md`](lab.md).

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

IPv6 clients are counted by their /64 network, which is what one household or server
normally holds; counting single addresses would limit nobody.

**Client addresses behind a proxy.** The limiter uses only the connection address uvicorn
reports, and never reads `X-Forwarded-For` itself (any client can send that header).
uvicorn replaces the connection address with the forwarded one only for connections from
addresses in `FORWARDED_ALLOW_IPS` (default `127.0.0.1`): correct for a reverse proxy on
the same machine. If the proxy runs elsewhere, set `FORWARDED_ALLOW_IPS` to its address,
never `*`. Without a proxy, nothing needs setting, and forwarded headers from clients are
ignored. Every client behind one proxy that does *not* forward addresses shares one limit.

## Packaging: one image, one origin

The [`Dockerfile`](../Dockerfile) builds a single image in three stages: the React app
is compiled with Node, the backend is installed into a virtualenv with the exact
versions in [`backend/requirements.lock`](../backend/requirements.lock), and only those
two results are copied onto `python:3.13-slim-trixie`. No compiler, Node, npm, pip, tests or
sources end up in it.

* **One origin.** The API also serves the compiled app (`POKERLAB_STATIC_DIR`, see
  `pokerlab/api/web.py`), so the browser talks to one address: no CORS and no second
  server. `/api/...` is always the API (an unknown API path is a JSON `404`, never the
  app's HTML). Hashed build files are cached for a year; `index.html` is revalidated on
  every load, so a deploy reaches browsers at once. A tab left open across a deploy
  reloads itself once when it asks for a file the new build no longer has.
* **One process.** `python -m pokerlab`, one uvicorn worker (see above).
* **Unprivileged.** It runs as user `pokerlab` (uid 10001), which can write only
  `/data` (the database) and `/backups`. Compose also makes the filesystem read-only,
  drops every Linux capability and forbids privilege escalation.
* **Health check.** `GET /api/health` every 30 s; Compose starts Caddy only once the app
  is healthy.
* **Settings.** Every `POKERLAB_*` variable can be set at run time; the image defaults
  are the public settings below.

### Security headers

Every response carries a Content Security Policy that allows scripts, styles, fonts and
requests only from the site itself (`script-src 'self'`, no `unsafe-inline`, no
`unsafe-eval`), so a script injected into the page would not run. That matters because
the client and profile keys are in the browser's local storage. Also: no framing
(`frame-ancestors 'none'`, `X-Frame-Options: DENY`), `nosniff`, `Referrer-Policy:
no-referrer`, a `Permissions-Policy` that turns off camera, microphone and location, and
`Cache-Control: no-store` on API responses. Caddy adds HSTS. The interactive API docs
(`/docs`) need a CDN and an inline script, so they alone get a looser policy. An
unexpected error returns `{"detail": "Internal server error"}`; the traceback goes to the
server log only.

## Docker Compose: HTTPS, backups

[`compose.yaml`](../compose.yaml) runs three containers on one machine:

| Service | What it does |
|---|---|
| `caddy` | HTTPS on ports 80/443. It gets and renews a Let's Encrypt certificate itself, redirects HTTP to HTTPS, asks for the staging password, compresses responses, adds HSTS and limits request bodies to 10 MB ([`deploy/caddy/Caddyfile`](../deploy/caddy/Caddyfile)). |
| `app` | PokerLab. No published port: it is reachable only through Caddy. |
| `backup` | A verified backup of the database at start and then daily, keeping 14 (no network access). Its health check fails when the newest backup is over 26 h old. |

```sh
./deploy/pokerlab.sh init pokerlab.example.org   # writes deploy/pokerlab.env, prints the password
./deploy/pokerlab.sh deploy
```

All three run with a read-only filesystem, no privilege escalation, no Linux
capabilities (Caddy keeps the one for ports 80 and 443), and memory, process and log-size
limits. All restart by themselves after a crash or a reboot.

### Who may use the site

`POKERLAB_ACCESS=staging` (the default, also if the setting is missing) puts a user name
and password in front of everything except `/api/health`; `public` opens the site. An
unlisted address is not protection: certificate transparency logs publish every host name
that gets a certificate, within minutes.

The password check is Caddy's `basic_auth`, and it buys a cookie holding a random 256-bit
token ([`staging.caddy`](../deploy/caddy/access/staging.caddy)). The cookie is needed
because browsers send a basic-auth password in the `Authorization` header, which PokerLab
itself uses for the profile key: with plain basic auth, playing works but saving progress
is refused. Missing secrets or a misspelled setting stop Caddy from starting. Everyone
shares one password; it is a gate for testers, not user accounts.

**Forwarded addresses are believed only from Caddy.** The containers share a private
network (`172.31.255.0/28`) where Caddy has the fixed address `172.31.255.2`, and the
app's `FORWARDED_ALLOW_IPS` is exactly that address. Caddy itself trusts no proxy in
front of it, so it discards any `X-Forwarded-For` a client sends and passes on the real
address. A client therefore cannot choose its rate-limit identity, and nothing but Caddy
can reach the app. The site is published on IPv4 only: the private network has no IPv6, so Docker would relay
IPv6 visitors from its own address and they would all share one rate limit. (If the subnet clashes with one on the host, change both addresses
and `FORWARDED_ALLOW_IPS` together.)

**Logs.** Caddy writes no access log. If you add one, delete the `X-PokerLab-Client` and
`Authorization` headers from it (the Caddyfile shows how): they are credentials.
PokerLab's own log has the client address, request line and status, never headers. Each
container keeps at most 5 log files of 10 MB.

### Backups and restoring

The progress database (profiles, answers, decisions, hand histories) is the only state
worth keeping. Live games are in memory by design, and `runs.sqlite3` holds only runs that can
be computed again. `python -m pokerlab.backup`
(see `pokerlab/backup.py`):

* **create**: copies a consistent snapshot with SQLite's online backup API while the
  server keeps writing, checks it (`PRAGMA integrity_check`), compresses it, then
  **restores it into a scratch file and opens it as the server would**, comparing row
  counts with the live database. Only a backup that passed is kept. The file name holds
  the UTC time; the newest 14 are kept.
* **verify FILE**: the same restore drill for any backup file.
* **restore FILE**: replaces the database. The current database (and its `-wal` and
  `-shm` files) is moved aside as `pokerlab.sqlite3.before-restore-<time>`, never
  deleted. A damaged backup is refused before anything is touched.

With Compose:

```sh
docker compose exec backup python -m pokerlab.backup create         # one now
docker compose exec backup python -m pokerlab.backup list
# Restore: stop the app (it holds the database open), restore, start it again.
docker compose stop app
docker compose run --rm --no-deps backup python -m pokerlab.backup restore /backups/<file>
docker compose start app
# Copy the backups to the current directory by hand:
docker compose cp backup:/backups ./pokerlab-backups
```

The backups live on a separate Docker volume on the same disk. That covers mistakes and
corruption, not the loss of the machine: `./deploy/pokerlab.sh offsite` copies them
elsewhere every day once configured ([`operations.md`](operations.md), section 9). The restore procedure was tested on the
running stack (see "Staging verification").

### Updating dependencies

`backend/requirements.lock` pins the exact runtime versions the tests ran with. After
upgrading packages in the development environment and passing the tests, regenerate it
from `backend/`:

```sh
.venv/bin/pip freeze --exclude-editable > /tmp/freeze.txt
.venv/bin/pip install --dry-run --ignore-installed -q -c /tmp/freeze.txt --report /tmp/r.json .
python3 -c "import json; [print(f\"{i['metadata']['name']}=={i['metadata']['version']}\")
  for i in json.load(open('/tmp/r.json'))['install'] if i['metadata']['name'] != 'pokerlab']"
```

## Without Docker

Build the frontend (`cd frontend && npm ci && npm run build`), then run one process
behind a reverse proxy on the same machine with the settings at the end of
[`deploy/public.env.example`](../deploy/public.env.example) (`POKERLAB_STATIC_DIR`
pointing at `frontend/dist`), and schedule `python -m pokerlab.backup create` daily.

## Performance

### Measured

Everything in this subsection was measured with simulated players on one test machine.
No real people and no rented server were involved.

Load test, 2026-12-25: the Compose stack from this repository in a Linux VM with **2
vCPUs and 2 GB of memory** (similar to the smallest cloud servers), running on an
older laptop that was also busy with other work. A rented server may be faster or
slower; it has not been measured. Simulated players come from `backend/scripts/loadtest.py`, each with its own
client key and address. Each one plays at **one decision per second**, plus a review
after every hand, a training question every 4 hands and progress uploads, which is
several times faster than a person plays. Each level ran for 60 s. Latencies are
measured at the client.

| Players | Requests/min | Hands/min | Errors | Gameplay median / p95 | Review median / p95 |
|---|---|---|---|---|---|
| 1 | 99 | 13 | 0 | 23 / 141 ms | 1.1 / 1.5 s |
| 5 | 324 | 40 | 0 | 50 / 351 ms | 2.8 / 4.9 s |
| 10 | 346 | 48 | 0 | 80 / 343 ms | 9.2 / 11.7 s |
| 20 | 426 | 66 | 0 | 72 / 447 ms | 17.5 / 22.4 s |

"Gameplay" means new game, deal and action requests; an action includes the
opponent's reply. No request failed at any level. From 5 players on, the app used
about 100% CPU (one core of two) and at most 82 MiB of memory. Idle, the app uses
50 MiB, Caddy 14 MiB and the backup job 17 MiB.

**The bottleneck is the coach's review.** One review costs about 1 s of CPU here, and
a single process runs Python code on one core at a time. The highest rate reached was 66
hands reviewed per minute (at 20 players); from 5 fast players on, reviews queue. Memory is not a concern (under 120 MiB).

**What was changed because of it.** The first run computed reviews in parallel
threads. Every gameplay request then waited behind all of them: at 20 players, the
gameplay median was 537 ms and the p95 2.8 s. Reviews now compute one at a time across
the server (`pokerlab/coach/review.py`). That changes scheduling only, not results.
Gameplay went to 72 ms median and 447 ms p95 at 20 players, and throughput rose 20%
(55 → 66 hands/min), because reviews finish in order instead of all finishing late.

**With a Lab simulation running** (Advanced vs Intermediate, 1 worker, nice +10)
the app container uses both cores (median 194% CPU). Gameplay stayed similar (96 ms
median / 509 ms p95 at 20 players), but reviews took about twice as long (p95 42 s at
20 players), because on 2 vCPUs the Lab worker takes the second core. On a 2-vCPU
server, keep `POKERLAB_LAB_WORKERS=1`. With a 4-vCPU plan, games and reviews keep
their headroom while a simulation runs.

**Stopping and restarting.** Stopping a running experiment took effect within
0.07–0.26 s each time (worker terminated, status `cancelled`, report marked
incomplete). A restart of the app container (`docker compose restart app`) was serving
again 20 s after the command was issued. Saved progress was intact; live games and
experiments were gone (`404`), as designed. No orphaned workers remained.

**Rate limits.** One extra client sending requests as fast as it could (1,375 in
30 s) received exactly the 60 per minute its bucket allows; the other 1,315 got
`429`. The 5 players running alongside got no `429` and kept a 80 ms gameplay median.
Through Caddy, a forged `X-Forwarded-For` changed nothing (30 equity requests, then
`429`, despite a new forged address on each request). **Players behind one shared
address** (a household, a campus, a mobile carrier's NAT) share the limits. Five fast
players from one address hit the review limit (60/min, shared by the review and
hand-record requests): about 30 reviewed hands per minute per address, i.e. roughly
15–30 people at a human pace. If many players share an address, raise `review` in
`DEFAULT_RULES`.

### Extrapolated (not measured)

How many real people one server can carry is an estimate that rests on an assumption
nobody has checked: that a person plays 1–2 hands a minute. Dividing the measured
throughput (about 60 reviewed hands a minute) by that gives **roughly 30–60 people
playing at the same moment** before reviews start to queue. It has not been tested: the
largest load test had 20 simulated players for one minute per level, on one machine.
Real play is burstier than the simulation, players may be faster, a Lab run halves review
speed, and a rented CPU may differ. The "15–30 people" behind one shared address, above,
is the same kind of estimate. Do not advertise a capacity before measuring it on the
real server. If reviews do queue, playing itself stayed responsive in the test; the next
step would be moving reviews to a worker process.

Run it yourself (needs the load-test override, which publishes the app on
127.0.0.1:8001 and trusts the Docker gateway's forwarded addresses; **never use it on
a public server**):

```sh
docker compose --env-file deploy/pokerlab.env -f compose.yaml -f deploy/compose.loadtest.yaml up -d
cd backend && python scripts/loadtest.py --users 1 5 10 20 --seconds 60 --forwarded [--lab 4000] [--flood 30]
docker stats pokerlab-app-1            # CPU and memory, in another terminal
```

## Staging verification

The containerized build was checked locally through Caddy over HTTPS
(`POKERLAB_DOMAIN=localhost`) with headless Chrome. Two independent browser contexts
each played a hand at the same time. Each got `404` for everything belonging to the
other (game state, deal, act, review, record, delete; experiment status, stop, CSV). A
second tab shared its context's key. The coach's review appeared after each hand.
Training scenarios were answered and graded. An experiment ran to completion and its
CSV downloaded. A stopped experiment was shown as incomplete and provisional.
Progress survived a container restart. API errors contained no stack traces, paths or
keys. No page reported a Content Security Policy violation. Play, Train, Lab and
Progress fit a 390 px phone screen without sideways scrolling. A backup was restored
into the running stack (see "Backups and restoring").

## Hosting

**For $0, as a student: Azure for Students**, without a credit card. Steps, costs and
limits: [`azure-students.md`](azure-students.md). This is the chosen route.

Other free offers, checked on 2026-12-25, and why they are not used:

| Offer | Problem for PokerLab |
|---|---|
| Render, free web service | No persistent disk (progress is lost on restart), sleeps after 15 minutes, 0.1 CPU |
| Railway, free plan | $5 of usage a month, 0.5 GB of memory, services sleep; needs changes to the setup |
| Koyeb, free service | Card required; 0.1 vCPU |
| Fly.io | Card required beyond a $1 trial; usage above the allowance is billed |
| Hugging Face Spaces | Docker Spaces now need a paid plan |
| Heroku student credit | Card required, use above $13 a month is charged; no persistent disk |
| Google Cloud `e2-micro` | Billing account with a payment method required; 1 GB of traffic a month |
| Oracle Always Free | The largest free server, but idle ones may be reclaimed; its sign-up terms (card) could not be read |

### Paid servers

Checked on 2026-12-25 on the providers' own pages unless noted; prices exclude tax.
Prices and stock change: check again before paying. PokerLab needs one always-on Linux
server with 2 vCPUs (one for games and reviews, one for the Lab) and 2 GB of memory or
more, and it is CPU-heavy at times.

| Option | Plan | Per month | Included | Can it be ordered? |
|---|---|---|---|---|
| **OVHcloud US** | VPS-1: 2 vCores / 4 GB / 40 GB NVMe | **from $4.54**; about $5.35 without a commitment (from a [review site](https://bestusavps.com/reviews/ovh/), not OVH's page) | IPv4, weekly backup, DDoS protection, Ubuntu 24.04 | No stock warning on the product page. The order form could not be read, so confirm price, term and US location there |
| **DigitalOcean** | Basic, 2 vCPU / 2 GB / 60 GB SSD | **$18**; weekly backups +20% = $21.60 | hourly billing, no commitment | Nothing on the page says otherwise |
| Hetzner | CX23 or CAX11: 2 vCPU / 4 GB / 40 GB | €5.99 / €6.49; backups +20% | EU only | **No**: "currently unavailable" for the whole CX and CAX range |
| Hetzner | CPX22 (EU) 2 vCPU / 4 GB; CPX11 (US) 2 vCPU / 2 GB | from €16.99; €17.99 | | Unclear: the page shows the same "unavailable" text under these plans |
| netcup | VPS 500 G12.5: 2 vCore / 4 GB / 64 GB | €8.26 on a 12-month contract | | No warning; needs a contract |
| Akamai (Linode) | Shared 4 GB: 2 vCPU / 4 GB | $24 | hourly billing | No warning |

**Recommendation if paying: OVHcloud US VPS-1, on the monthly plan without a commitment.** It is the
cheapest suitable server that appears to be available, and has twice the memory of the
$18 alternatives. It replaces the earlier recommendation, Hetzner's CX23, which cannot be
ordered at the moment. **If OVH's order form shows no US stock or a much higher price,
take the DigitalOcean server**: about four times the price, but simple to order, billed by
the hour and easy to delete. The setup is identical on any Ubuntu server.

PokerLab has not been run on either. OVH's page does not say how its shared CPUs behave
under sustained load, which is what a Lab experiment produces; the staging period is the
time to find out, before any commitment.

Platform services (Fly.io, Render, Railway) would remove server maintenance, but cost more
for this always-on, CPU-heavy workload, and need changes: they terminate TLS themselves
(no Caddy, so no staging password from this repository), `FORWARDED_ALLOW_IPS` would have
to name their proxy, and backups would work differently.

**A domain** is not needed for staging: a free `sslip.io` name for the server's address
gets a normal certificate. Buy one (roughly $10–15 a year) before inviting the public. The
reasons are in [`operations.md`](operations.md), section 3.

## Not covered yet

* **No accounts.** Anyone can make up new client keys. Abuse protection is the per-IP
  rate limit, which people behind one address share and which a source with many
  addresses (for example IPv6 ranges) can get around. If abuse appears, put the site
  behind a service that limits by client (Cloudflare, for example) or add sign-in.
* **One process.** It does not scale beyond one machine, and a deploy or restart ends
  live games and experiments (about 20 s of downtime).
* **Reviews are capacity-limited** (about 60 a minute per server; see Performance).
* **Alerts reach you, not a fix.** Monitoring reports a problem within about 20 minutes;
  someone still has to act. A hung container is reported, not restarted.
* **Off-site backups and alerts need accounts**, and do nothing until configured
  ([`operations.md`](operations.md)).
* **Security updates need a deploy.** `./deploy/pokerlab.sh deploy` rebuilds on the newest
  base images and fetches the newest Caddy 2.11; do it monthly even without code changes.

## Dependency check (2026-12-25)

* **Python packages** (`pip-audit` on `requirements.lock`): no known vulnerabilities.
* **Frontend**: nothing in what is shipped to browsers. Two development tools had
  advisories (Vite's development server, critical; parse5, high) and were updated.
* **App image** (Trivy, high and critical): no critical findings and nothing with a fix
  available. The rest are in Debian's base system, mostly command-line tools and an SQLite
  extension (FTS5) that PokerLab does not use. `pip` and its bundled libraries were removed from the image.
* **Caddy 2.11.9 image**: 9 high findings in Caddy itself and its libraries, mostly denial
  of service, and more in Alpine tools it does not use. No newer image existed; deploys
  pick one up when it appears.
* **Secrets**: none found in the image; `deploy/pokerlab.env`, `deploy/rclone.conf` and
  databases are ignored by git and by the image build.
