"""Load test: simulated players against a running PokerLab server.

    python scripts/loadtest.py --url http://127.0.0.1:8001 --users 1 5 10 20 --seconds 60

Standard library only, so it runs anywhere Python does. Each simulated player behaves
like the web app: it creates a progress profile and a game, then plays hands. On its
turn it thinks for ``--think`` seconds (on average) and checks, calls, bets, raises or
folds. After every hand it fetches the coach's review and the hand record (as the app
does) and saves the hand to its profile. Every few hands it answers a training question
and uploads a progress record. Every player has its own client key.

**Client addresses.** The server limits requests per client IP. Connected directly to
the app from an address in its ``FORWARDED_ALLOW_IPS`` (as a reverse proxy would be),
``--forwarded`` gives each player its own address in ``X-Forwarded-For``
(``198.18.x.y``, a range reserved for benchmarks), so each one has its own limits, as
real players behind one proxy would. Without it, all players share one address.

**Other loads.** ``--lab HANDS`` runs one Simulation Lab experiment through each level
(and stops it at the end of the level). ``--flood SECONDS`` adds one client that sends
requests as fast as it can, to show the rate limiter turning it away while the players
continue.

Results (JSON) go to ``--out``: per level and request kind, the count, median, 95th
percentile and maximum latency, and errors. Server CPU and memory are measured
separately (``docker stats`` or ``ps``), see docs/deployment.md.
"""

from __future__ import annotations

import argparse
import base64
import http.client
import json
import os
import random
import statistics
import sys
import threading
import time
from collections import defaultdict
from urllib.parse import urlsplit

GAMEPLAY = ("new_game", "deal", "act")
COACHING = ("review", "record")


class Client:
    """One keep-alive HTTP connection with this player's headers."""

    def __init__(self, url: str, ip: str | None, results: Results):
        u = urlsplit(url)
        self.https = u.scheme == "https"
        self.host, self.port = u.hostname, u.port or (443 if self.https else 80)
        self.key = base64.urlsafe_b64encode(os.urandom(32)).rstrip(b"=").decode()
        self.headers = {"X-PokerLab-Client": self.key, "Content-Type": "application/json"}
        if ip:
            self.headers["X-Forwarded-For"] = ip
        self.results = results
        self.conn: http.client.HTTPConnection | None = None

    def _connect(self) -> http.client.HTTPConnection:
        if self.conn is None:
            if self.https:
                import ssl

                ctx = ssl.create_default_context()
                ctx.check_hostname = False
                ctx.verify_mode = ssl.CERT_NONE  # a local test certificate
                self.conn = http.client.HTTPSConnection(
                    self.host, self.port, context=ctx, timeout=60
                )
            else:
                self.conn = http.client.HTTPConnection(self.host, self.port, timeout=60)
        return self.conn

    def call(self, kind: str, method: str, path: str, body=None, headers=None):
        data = None if body is None else json.dumps(body).encode()
        h = {**self.headers, **(headers or {})}
        t0 = time.perf_counter()
        try:
            conn = self._connect()
            conn.request(method, path, body=data, headers=h)
            r = conn.getresponse()
            raw = r.read()
            status = r.status
        except (OSError, http.client.HTTPException) as exc:
            self.conn = None
            self.results.add(kind, time.perf_counter() - t0, 0, type(exc).__name__)
            return 0, None
        self.results.add(kind, time.perf_counter() - t0, status)
        try:
            return status, json.loads(raw) if raw else None
        except ValueError:
            return status, None


class Results:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.samples: dict[str, list[float]] = defaultdict(list)
        self.status: dict[str, dict[int, int]] = defaultdict(lambda: defaultdict(int))
        self.errors: dict[str, int] = defaultdict(int)
        self.hands = 0

    def add(self, kind: str, seconds: float, status: int, error: str | None = None) -> None:
        with self.lock:
            self.status[kind][status] += 1
            if error:
                self.errors[error] += 1
            elif status < 500 and status != 429:
                self.samples[kind].append(seconds)

    def summary(self) -> dict:
        def stats(xs: list[float]) -> dict:
            if not xs:
                return {"n": 0}
            xs = sorted(xs)
            p95 = xs[min(len(xs) - 1, int(0.95 * len(xs)))]
            return {
                "n": len(xs),
                "median_ms": round(statistics.median(xs) * 1000, 1),
                "p95_ms": round(p95 * 1000, 1),
                "max_ms": round(xs[-1] * 1000, 1),
            }

        with self.lock:
            kinds = {
                k: {**stats(v), "status": dict(self.status[k])} for k, v in self.samples.items()
            }
            for k, st in self.status.items():
                kinds.setdefault(k, {"n": 0, "status": dict(st)})
            groups = {
                "gameplay": stats([x for k in GAMEPLAY for x in self.samples.get(k, [])]),
                "coaching": stats([x for k in COACHING for x in self.samples.get(k, [])]),
                "all": stats([x for v in self.samples.values() for x in v]),
            }
            total = sum(sum(s.values()) for s in self.status.values())
            failed = sum(
                n for s in self.status.values() for c, n in s.items() if c == 0 or c >= 500
            )
            limited = sum(s.get(429, 0) for s in self.status.values())
            return {
                "requests": total,
                "errors": failed,
                "error_rate": round(failed / total, 4) if total else None,
                "rate_limited": limited,
                "hands": self.hands,
                "groups": groups,
                "kinds": kinds,
                "transport_errors": dict(self.errors),
            }


def choose(legal: dict, rng: random.Random) -> dict:
    roll = rng.random()
    if legal.get("can_raise") and roll < 0.15:
        return {"action": legal["raise_type"], "amount": legal["min_raise_to"]}
    if legal.get("can_check"):
        return {"action": "check"}
    if legal.get("can_call") and roll < 0.85:
        return {"action": "call"}
    return {"action": "fold"}


def player(url: str, ip: str | None, think: float, stop: threading.Event, res: Results, seed: int):
    rng = random.Random(seed)
    c = Client(url, ip, res)
    time.sleep(rng.random() * think)  # players arrive at different moments
    status, prof = c.call("profile", "POST", "/api/profiles", {"name": "Load test"})
    auth = {"Authorization": f"Bearer {prof['key']}"} if status == 201 and prof else None
    sid = None
    hands = 0
    while not stop.is_set():
        if sid is None:
            status, body = c.call("new_game", "POST", "/api/sessions", {})
            if status != 201:
                time.sleep(1)
                continue
            sid = body["state"]["session_id"]
        status, body = c.call("deal", "POST", f"/api/sessions/{sid}/hands")
        if status == 409:  # the game is over: start another
            c.call("delete_game", "DELETE", f"/api/sessions/{sid}")
            sid = None
            continue
        if status != 200:
            time.sleep(1)
            continue
        state = body["state"]
        while state["status"] == "in_hand" and state.get("legal") and not stop.is_set():
            time.sleep(rng.uniform(0.5, 1.5) * think)
            status, body = c.call(
                "act", "POST", f"/api/sessions/{sid}/actions", choose(state["legal"], rng)
            )
            if status != 200:
                break
            state = body["state"]
        if state["status"] == "in_hand":
            continue
        hands += 1
        with res.lock:
            res.hands += 1
        n = state["hand_number"]
        c.call("review", "GET", f"/api/sessions/{sid}/hands/{n}/review")
        status, record = c.call("record", "GET", f"/api/sessions/{sid}/hands/{n}/record")
        if auth and status == 200:
            c.call("save_hand", "POST", "/api/profile/hands", {"hands": [record]}, auth)
        if hands % 4 == 0:
            status, sc = c.call("training", "GET", "/api/training/scenario")
            if status == 200:
                time.sleep(think)
                c.call("answer", "POST", "/api/training/answer",
                       {"id": sc["id"], "choice": rng.choice(sc["choices"])["key"]})  # fmt: skip
        if auth and hands % 3 == 0:
            rec = {"id": f"lt-{seed}-{hands}", "t": time.time() * 1000, "concept": "pot_odds",
                   "difficulty": "beginner", "grade": "good"}  # fmt: skip
            c.call("save_progress", "POST", "/api/profile/records", {"answers": [rec]}, auth)
        time.sleep(think)  # reading the review before the next hand
    if sid:
        c.call("delete_game", "DELETE", f"/api/sessions/{sid}")


def lab_runner(
    url: str, ip: str | None, hands: int, stop: threading.Event, res: Results, out: dict
):
    c = Client(url, ip, res)
    cfg = {
        "strategies": ["advanced", "intermediate"],
        "hands": hands,
        "seed": random.randrange(10**6),
    }
    status, job = c.call("lab_submit", "POST", "/api/lab/experiments", cfg)
    out["submit_status"] = status
    if status != 202:
        out["detail"] = job
        return
    t0 = time.time()
    while not stop.is_set():
        status, view = c.call("lab_poll", "GET", f"/api/lab/experiments/{job['id']}")
        if status == 200 and view["status"] not in ("queued", "running"):
            out.update(status=view["status"], seconds=round(time.time() - t0, 1))
            return
        if status == 200:
            out["hands_done"] = view["progress"]["hands_done"]
        time.sleep(1)
    status, view = c.call("lab_cancel", "DELETE", f"/api/lab/experiments/{job['id']}")
    out.update(status="stopped at the end of the level", seconds=round(time.time() - t0, 1))
    end = time.time() + 15
    while time.time() < end:  # how long until the stop takes effect
        status, view = c.call("lab_poll", "GET", f"/api/lab/experiments/{job['id']}")
        if status == 200 and view["status"] not in ("queued", "running"):
            out["after_stop"] = {
                "status": view["status"],
                "complete": (view["report"] or {}).get("complete"),
            }
            out["stop_seconds"] = round(time.time() - t0 - out["seconds"], 2)
            return
        time.sleep(0.2)


def flooder(url: str, ip: str | None, stop: threading.Event, res: Results):
    c = Client(url, ip, res)
    while not stop.is_set():
        c.call("flood", "GET", "/api/training/scenario")


def run_level(args, users: int) -> dict:
    res, flood_res = Results(), Results()
    stop = threading.Event()
    ip = (lambda i: f"198.18.{i // 250}.{i % 250 + 1}") if args.forwarded else (lambda i: None)
    threads = [
        threading.Thread(
            target=player, args=(args.url, ip(i), args.think, stop, res, 1000 * users + i)
        )
        for i in range(users)
    ]
    lab: dict = {}
    if args.lab:
        threads.append(
            threading.Thread(target=lab_runner, args=(args.url, ip(900), args.lab, stop, res, lab))
        )
    flood_stop = threading.Event()
    if args.flood:
        threads.append(
            threading.Thread(target=flooder, args=(args.url, ip(901), flood_stop, flood_res))
        )
    t0 = time.time()
    for t in threads:
        t.start()
    if args.flood:
        time.sleep(min(args.flood, args.seconds))
        flood_stop.set()
    time.sleep(max(0, args.seconds - (time.time() - t0)))
    stop.set()
    for t in threads:
        t.join(timeout=90)
    out = {"users": users, "seconds": round(time.time() - t0, 1), **res.summary()}
    if args.lab:
        out["lab"] = lab
    if args.flood:
        out["flood"] = flood_res.summary()
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--url", default="http://127.0.0.1:8001")
    ap.add_argument("--users", type=int, nargs="+", default=[1, 5, 10, 20])
    ap.add_argument("--seconds", type=float, default=60)
    ap.add_argument("--think", type=float, default=1.0, help="mean seconds per decision")
    ap.add_argument("--forwarded", action="store_true", help="give each player its own address")
    ap.add_argument("--lab", type=int, default=0, help="also run a Lab experiment of HANDS")
    ap.add_argument("--flood", type=float, default=0, help="add a flooding client for SECONDS")
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    levels = []
    for n in args.users:
        r = run_level(args, n)
        g = r["groups"]
        print(
            f"{n:>3} users  {r['requests']:>5} req  {r['hands']:>4} hands  errors {r['errors']}"
            f"  429 {r['rate_limited']}  gameplay p50/p95 {g['gameplay'].get('median_ms')}/"
            f"{g['gameplay'].get('p95_ms')} ms  coaching p50/p95 {g['coaching'].get('median_ms')}/"
            f"{g['coaching'].get('p95_ms')} ms" + (f"  lab {r['lab']}" if args.lab else ""),
            flush=True,
        )
        if args.flood:
            f = r["flood"]
            print(
                f"      flood: {f['requests']} req, {f['rate_limited']} refused (429)", flush=True
            )
        levels.append(r)
    if args.out:
        with open(args.out, "w") as fh:
            json.dump({"args": vars(args), "levels": levels}, fh, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
