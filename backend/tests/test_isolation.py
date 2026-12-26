"""Users cannot see, change or disrupt each other's games and Lab experiments.

Each client is identified by an anonymous key (``X-PokerLab-Client``); see
``pokerlab.api.owner``. Most tests use the in-process client; the concurrency tests run
a real uvicorn server and several HTTP clients at once.
"""

from __future__ import annotations

import logging
import socket
import threading
import time
from array import array
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient

from pokerlab.api.app import create_app
from pokerlab.api.owner import HEADER, owner_of
from pokerlab.api.store import SessionStore, StoreFull
from pokerlab.lab import jobs as J
from pokerlab.lab import simulate as SIM
from pokerlab.lab.config import LabConfig
from pokerlab.lab.jobs import LabJobs, OwnerBusy
from pokerlab.session import HeadsUpSession, SessionStatus

from .helpers import client_headers, client_key

LAB_CFG = {"strategies": ["basic", "random"], "hands": 400, "seed": 5}


@pytest.fixture
def app():
    a = create_app(lab=LabJobs(workers=0), allow_seed=True)
    yield a
    a.state.lab.shutdown()


def users(app, *names: str) -> list[TestClient]:
    return [TestClient(app, headers=client_headers(n)) for n in names]


def play_hand(c, sid: str) -> dict:
    """Play one hand by checking or calling; returns the state after it."""
    state = c.post(f"/api/sessions/{sid}/hands").json()["state"]
    while state["status"] == "in_hand":
        legal = state["legal"]
        action = "check" if legal["can_check"] else "call"
        state = c.post(f"/api/sessions/{sid}/actions", json={"action": action}).json()["state"]
    return state


def finish(c, job_id: str, timeout: float = 60) -> dict:
    end = time.time() + timeout
    while time.time() < end:
        v = c.get(f"/api/lab/experiments/{job_id}").json()
        if v["status"] not in ("queued", "running"):
            return v
        time.sleep(0.02)
    raise AssertionError("experiment did not finish")


# --------------------------------------------------------------------------- games


def test_another_users_game_is_invisible_on_every_endpoint(app):
    alice, bob = users(app, "alice", "bob")
    sid = alice.post("/api/sessions", json={"seed": 3}).json()["state"]["session_id"]
    state = play_hand(alice, sid)
    n = state["hand_number"]
    for method, path in [
        ("get", f"/api/sessions/{sid}"),
        ("post", f"/api/sessions/{sid}/hands"),
        ("get", f"/api/sessions/{sid}/hands/{n}/review"),
        ("get", f"/api/sessions/{sid}/hands/{n}/record"),
        ("delete", f"/api/sessions/{sid}"),
    ]:
        r = getattr(bob, method)(path)
        assert r.status_code == 404, (method, path, r.status_code)
        assert r.json()["detail"] in ("Session not found",)  # same as a missing game
    r = bob.post(f"/api/sessions/{sid}/actions", json={"action": "fold"})
    assert r.status_code == 404
    # Alice's game is untouched and still hers.
    assert alice.get(f"/api/sessions/{sid}").json()["hand_number"] == n
    assert alice.get(f"/api/sessions/{sid}/hands/{n}/review").status_code == 200
    assert alice.get(f"/api/sessions/{sid}/hands/{n}/record").status_code == 200
    assert alice.delete(f"/api/sessions/{sid}").status_code == 204


def test_a_client_key_is_required_and_never_echoed(app, caplog):
    caplog.set_level(logging.DEBUG)
    anon = TestClient(app)
    assert anon.post("/api/sessions", json={}).status_code == 400
    assert anon.get("/api/lab/experiments").status_code == 400
    for bad in ("short", "x" * 129, "has spaces in it but is long enough to pass length", "é" * 40):
        try:
            r = anon.post("/api/sessions", json={}, headers={HEADER: bad})
        except UnicodeEncodeError:  # httpx refuses non-ASCII header values itself
            continue
        assert r.status_code == 400 and bad not in r.text
    # A valid key appears in no response body and no log line, even on errors.
    key = client_key("secret")
    c = TestClient(app, headers={HEADER: key})
    sid = c.post("/api/sessions", json={}).json()["state"]["session_id"]
    bodies = [
        c.get(f"/api/sessions/{sid}").text,
        c.get("/api/sessions/nope").text,
        c.post(f"/api/sessions/{sid}/actions", json={"action": "raise", "amount": 1}).text,
        c.post("/api/lab/experiments", json={**LAB_CFG, "hands": 1}).text,
        c.get("/api/lab/experiments/nope").text,
    ]
    assert all(key not in b for b in bodies)
    assert key not in caplog.text and owner_of(key) not in caplog.text


def test_public_endpoints_need_no_key(app):
    anon = TestClient(app)
    assert anon.get("/api/health").status_code == 200
    assert anon.get("/api/lab/strategies").status_code == 200
    assert anon.post("/api/lab/estimate", json=LAB_CFG).status_code == 200
    assert anon.get("/api/training/scenario?seed=1").status_code == 200
    assert anon.post("/api/equity", json={"players": ["AsAh", "KsKh"]}).status_code == 200


def test_a_full_server_never_ends_a_live_game():
    store = SessionStore(max_sessions=3)
    live = [HeadsUpSession() for _ in range(3)]
    for i, s in enumerate(live):
        store.add(s, f"owner{i}")
    with pytest.raises(StoreFull):
        store.add(HeadsUpSession(), "newcomer")
    assert all(store.get(s.id, f"owner{i}") is s for i, s in enumerate(live))
    # A finished game, or one idle for long enough, makes room.
    live[0].status = SessionStatus.GAME_OVER
    store.add(HeadsUpSession(), "newcomer")
    assert store.get(live[0].id, "owner0") is None
    live[1].last_active -= store.evict_idle + 1
    store.add(HeadsUpSession(), "another")
    assert store.get(live[1].id, "owner1") is None
    assert store.get(live[2].id, "owner2") is live[2]


def test_full_server_is_reported_as_503():
    a = create_app(store=SessionStore(max_sessions=1), lab=LabJobs(workers=0))
    alice, bob = users(a, "alice", "bob")
    sid = alice.post("/api/sessions", json={}).json()["state"]["session_id"]
    r = bob.post("/api/sessions", json={})
    assert r.status_code == 503 and "full" in r.json()["detail"]
    assert alice.get(f"/api/sessions/{sid}").status_code == 200


def test_a_sixth_game_replaces_only_the_owners_least_recent_one():
    store = SessionStore(per_owner=5)
    other = HeadsUpSession()
    store.add(other, "bob")
    mine = [HeadsUpSession() for _ in range(5)]
    for s in mine:
        store.add(s, "alice")
    store.get(mine[0].id, "alice")  # used recently: mine[1] is now the least recent
    store.add(HeadsUpSession(), "alice")
    assert store.count("alice") == 5
    assert store.get(mine[1].id, "alice") is None
    assert store.get(mine[0].id, "alice") is mine[0]
    assert store.get(other.id, "bob") is other


# --------------------------------------------------------------------------- lab


def test_another_users_experiment_is_invisible_on_every_endpoint(app):
    alice, bob = users(app, "alice", "bob")
    job = alice.post("/api/lab/experiments", json=LAB_CFG).json()
    jid = job["id"]
    assert len(jid) == 32  # a full uuid4, not a short prefix
    assert bob.get("/api/lab/experiments").json()["experiments"] == []
    for method, path in [
        ("get", f"/api/lab/experiments/{jid}"),
        ("delete", f"/api/lab/experiments/{jid}"),
        ("get", f"/api/lab/experiments/{jid}/deals.csv"),
    ]:
        r = getattr(bob, method)(path)
        assert r.status_code == 404, (method, path)
    v = finish(alice, jid)
    assert v["status"] == "done"  # Bob's cancel did nothing
    assert [j["id"] for j in alice.get("/api/lab/experiments").json()["experiments"]] == [jid]
    csv = alice.get(f"/api/lab/experiments/{jid}/deals.csv")
    assert csv.status_code == 200 and csv.text.startswith("a,b,session")
    assert bob.get(f"/api/lab/experiments/{jid}/deals.csv").status_code == 404


def test_one_active_experiment_per_owner(monkeypatch):
    gate = threading.Event()
    real = J.run_block
    monkeypatch.setattr(J, "run_block", lambda t: (gate.wait(10), real(t))[1])
    lab = LabJobs(workers=0)
    try:
        cfg = LabConfig.build(**LAB_CFG)
        first = lab.submit(cfg, "alice")
        with pytest.raises(OwnerBusy):
            lab.submit(LabConfig.build(**{**LAB_CFG, "seed": 6}), "alice")
        bob = lab.submit(LabConfig.build(**{**LAB_CFG, "seed": 7}), "bob")  # others unaffected
        assert bob["status"] == "queued"
        lab.cancel(first["id"], "alice")
        gate.set()
        end = time.time() + 30
        while lab.get(first["id"], "alice")["status"] == "running" and time.time() < end:
            time.sleep(0.01)
        # Once finished, Alice may submit again.
        assert lab.submit(LabConfig.build(**{**LAB_CFG, "seed": 8}), "alice")["id"]
    finally:
        gate.set()
        lab.shutdown()


def test_per_owner_history_survives_other_owners(monkeypatch):
    monkeypatch.setattr(J, "run_block", lambda t: _fake_block(t))
    lab = LabJobs(workers=0)
    try:
        mine = lab.submit(LabConfig.build(**LAB_CFG), "alice")
        _wait_done(lab, mine["id"], "alice")
        for seed in range(30):  # far more than HISTORY, all by someone else
            j = lab.submit(LabConfig.build(**{**LAB_CFG, "seed": 100 + seed}), "bob")
            _wait_done(lab, j["id"], "bob")
        assert lab.get(mine["id"], "alice")["status"] == "done"
        assert len(lab.list("bob")) == J.HISTORY
        # The global cap still bounds memory: past MAX_JOBS, the oldest go (documented).
        monkeypatch.setattr(J, "MAX_JOBS", 5)
        j = lab.submit(LabConfig.build(**{**LAB_CFG, "seed": 999}), "carol")
        _wait_done(lab, j["id"], "carol")
        lab.submit(LabConfig.build(**{**LAB_CFG, "seed": 998}), "carol")
        assert lab.get(mine["id"], "alice") is None
    finally:
        lab.shutdown()


def test_shared_cache_gives_identical_results_and_no_shared_state():
    lab = LabJobs(workers=0)
    try:
        cfg = LabConfig.build(**LAB_CFG)
        a = lab.submit(cfg, "alice")
        a = _wait_done(lab, a["id"], "alice")
        b = lab.submit(cfg, "bob")
        assert b["status"] == "done" and all(m["cached"] for m in b["matchups"])
        assert b["report"] == a["report"]  # reproducible across owners
        assert b["id"] != a["id"]
        # Nothing about Alice's job is in Bob's result.
        assert a["id"] not in repr(b) and "alice" not in repr(b)
        # Changing one owner's result in memory cannot change the other's or the cache's.
        job_b = lab._jobs[b["id"]]
        job_b.matchups[0].report["estimate"]["bb_per_100"] = 12345.0
        job_b.report["matchups"][0]["estimate"]["bb_per_100"] = 12345.0
        assert lab.get(a["id"], "alice")["report"] == a["report"]
        c = lab.submit(cfg, "carol")
        assert c["report"] == a["report"]
    finally:
        lab.shutdown()


def _fake_block(task):
    """A finished session with zero results (fast; the history test needs many jobs)."""
    zeros = array("i", [0] * task.deals)
    return SIM.BlockResult(
        a=task.a,
        b=task.b,
        session=task.session,
        deals=task.deals,
        table1=zeros,
        table2=array("i", zeros),
        counters={k: dict.fromkeys(SIM.COUNTERS, 0) for k in ("a", "b")},
        hand_counters={**dict.fromkeys(SIM.HAND_COUNTERS, 0), "hands": 2 * task.deals},
    )


def _wait_done(lab, job_id, owner, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        v = lab.get(job_id, owner)
        if v["status"] not in ("queued", "running"):
            return v
        time.sleep(0.005)
    raise AssertionError("job did not finish")


# --------------------------------------------------------------------------- concurrency


@pytest.fixture
def server():
    """A real uvicorn server on a free port, as deployed: one process, a thread pool."""
    app = create_app(lab=LabJobs(workers=0), allow_seed=True)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    t = threading.Thread(target=srv.run, daemon=True)
    t.start()
    end = time.time() + 10
    while not srv.started and time.time() < end:
        time.sleep(0.01)
    yield app, f"http://127.0.0.1:{port}"
    srv.should_exit = True
    t.join(10)
    app.state.lab.shutdown()


def test_simultaneous_players_stay_independent(server):
    app, base = server
    n_users, hands = 8, 6

    def player(i: int) -> tuple[str, list[int]]:
        with httpx.Client(base_url=base, headers=client_headers(f"user{i}"), timeout=60) as c:
            state = c.post("/api/sessions", json={"seed": 100 + i, "starting_stack": 500}).json()
            sid = state["state"]["session_id"]
            totals = []
            for _ in range(hands):
                st = play_hand(c, sid)
                totals.append(sum(p["stack"] for p in st["players"]))
                if st["status"] == "game_over":
                    break
            return sid, totals

    with ThreadPoolExecutor(n_users) as ex:
        results = list(ex.map(player, range(n_users)))
    for _sid, totals in results:
        assert totals and all(t == 1000 for t in totals)  # chips conserved in every game
    # Every user can reach only their own game.
    with httpx.Client(base_url=base, timeout=30) as c:
        for i, (sid, _) in enumerate(results):
            own = client_headers(f"user{i}")
            other = client_headers(f"user{(i + 1) % n_users}")
            assert c.get(f"/api/sessions/{sid}", headers=own).status_code == 200
            assert c.get(f"/api/sessions/{sid}", headers=other).status_code == 404


def test_simultaneous_moves_in_one_game_never_corrupt_it(server):
    app, base = server
    headers = client_headers("racer")
    with httpx.Client(base_url=base, headers=headers, timeout=60) as c:
        sid = c.post("/api/sessions", json={"seed": 9}).json()["state"]["session_id"]
        for _ in range(4):
            state = c.post(f"/api/sessions/{sid}/hands").json()["state"]
            if state["status"] != "in_hand":
                continue

            def move(_):
                with httpx.Client(base_url=base, headers=headers, timeout=60) as cc:
                    return cc.post(f"/api/sessions/{sid}/actions", json={"action": "call"})

            with ThreadPoolExecutor(8) as ex:
                codes = [r.status_code for r in ex.map(move, range(8))]
            # Moves are applied one at a time: some succeed, the rest are refused as out
            # of turn or illegal, and nothing fails.
            assert all(code in (200, 400, 409) for code in codes), codes
            assert codes.count(200) >= 1
            st = c.get(f"/api/sessions/{sid}").json()
            while st["status"] == "in_hand":
                legal = st["legal"]
                a = "check" if legal["can_check"] else "call"
                st = c.post(f"/api/sessions/{sid}/actions", json={"action": a}).json()["state"]
            assert sum(p["stack"] for p in st["players"]) == 2000
            if st["status"] == "game_over":
                break


def test_simultaneous_submissions_cannot_bypass_the_quota(server, monkeypatch):
    app, base = server
    gate = threading.Event()
    real = J.run_block
    monkeypatch.setattr(J, "run_block", lambda t: (gate.wait(10), real(t))[1])
    headers = client_headers("greedy")

    def submit(seed):
        with httpx.Client(base_url=base, headers=headers, timeout=30) as c:
            return c.post("/api/lab/experiments", json={**LAB_CFG, "seed": seed}).status_code

    try:
        with ThreadPoolExecutor(8) as ex:
            codes = list(ex.map(submit, range(8)))
        assert sorted(codes) == [202] + [429] * 7

        # Different owners at the same time each get their slot (global limit is 8).
        def other(i):
            with httpx.Client(base_url=base, headers=client_headers(f"o{i}"), timeout=30) as c:
                return c.post("/api/lab/experiments", json={**LAB_CFG, "seed": 50 + i})

        with ThreadPoolExecutor(7) as ex:
            assert [r.status_code for r in ex.map(other, range(7))] == [202] * 7
        with httpx.Client(base_url=base, headers=client_headers("late"), timeout=30) as c:
            assert c.post("/api/lab/experiments", json=LAB_CFG).status_code == 429  # full
    finally:
        gate.set()
