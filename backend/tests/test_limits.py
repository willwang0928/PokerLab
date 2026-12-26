"""Resource limits for a public server: rate limits, the Lab's switch, its estimated-time
budget, its actual-time limit, stopping running sessions, and worker priority."""

from __future__ import annotations

import multiprocessing
import os
import threading
import time

import pytest
from fastapi.testclient import TestClient

from pokerlab.api.app import create_app
from pokerlab.api.ratelimit import RateLimiter, client_id
from pokerlab.lab import jobs as J
from pokerlab.lab.config import LabConfig
from pokerlab.lab.jobs import LabJobs, OverBudget

from .helpers import client_headers

SMALL = {"strategies": ["basic", "random"], "hands": 400, "seed": 5}


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


# --------------------------------------------------------------------------- rate limits


def test_limiter_allows_the_limit_then_waits_for_the_window():
    clock = Clock()
    rl = RateLimiter({"x": (3, 60)}, clock=clock)
    assert [rl.hit("x", "1.2.3.4") for _ in range(3)] == [None, None, None]
    assert rl.hit("x", "1.2.3.4") == pytest.approx(60)
    assert rl.hit("x", "5.6.7.8") is None  # another client has its own counter
    clock.t += 30
    assert rl.hit("x", "1.2.3.4") == pytest.approx(30)
    clock.t += 30
    assert rl.hit("x", "1.2.3.4") is None  # a new window


def test_limiter_memory_is_bounded_and_expired_counters_are_removed():
    clock = Clock()
    rl = RateLimiter({"x": (5, 60)}, max_clients=100, clock=clock)
    for i in range(1000):
        rl.hit("x", f"10.0.{i // 256}.{i % 256}")
    assert len(rl) == 100  # never more than max_clients
    clock.t += 61
    rl.hit("x", "192.168.0.1")
    assert len(rl) == 1  # every expired counter is gone


def test_ipv6_clients_are_counted_by_their_64_bit_network():
    assert client_id("203.0.113.9") == "203.0.113.9"
    assert client_id("2001:db8:1:2::1") == client_id("2001:db8:1:2:ffff::9") == "2001:db8:1:2::/64"
    assert client_id("2001:db8:1:3::1") != client_id("2001:db8:1:2::1")
    assert client_id("::ffff:203.0.113.9") == "203.0.113.9"
    assert client_id("fe80::1%eth0") == "fe80::/64"
    assert client_id("testclient") == "testclient"


def test_rate_limits_over_http_ignore_forwarded_headers():
    app = create_app(rate_limit=RateLimiter({**_rules(), "equity": (2, 60)}))
    c = TestClient(app)
    body = {"players": ["AsAh", "KsKh"], "iterations": 100}
    assert c.post("/api/equity", json=body).status_code == 200
    assert c.post("/api/equity", json=body).status_code == 200
    # A client cannot pose as someone else with a forwarded header: the app uses only
    # the connection's address (which uvicorn rewrites only for trusted proxies).
    r = c.post("/api/equity", json=body, headers={"X-Forwarded-For": "203.0.113.9"})
    assert r.status_code == 429
    assert int(r.headers["Retry-After"]) >= 1 and "Too many requests" in r.json()["detail"]
    r = c.post("/api/equity", json=body, headers={"X-Real-IP": "203.0.113.10"})
    assert r.status_code == 429
    # Other buckets are separate: playing still works.
    g = TestClient(app, headers=client_headers("a"))
    assert g.post("/api/sessions", json={}).status_code == 201


def test_rate_limits_are_off_by_default(monkeypatch):
    monkeypatch.delenv("POKERLAB_RATE_LIMIT", raising=False)
    app = create_app()
    assert app.state.rate_limit is None
    c = TestClient(app)
    body = {"players": ["AsAh", "KsKh"], "iterations": 100}
    assert all(c.post("/api/equity", json=body).status_code == 200 for _ in range(40))
    monkeypatch.setenv("POKERLAB_RATE_LIMIT", "1")
    assert isinstance(create_app().state.rate_limit, RateLimiter)


def test_every_limited_bucket_exists():
    """Every route that names a bucket names a real one (a typo would fail at startup)."""
    create_app(rate_limit=RateLimiter())


def _rules():
    from pokerlab.api.ratelimit import DEFAULT_RULES

    return dict(DEFAULT_RULES)


# --------------------------------------------------------------------------- lab switch


def test_the_lab_can_be_switched_off(monkeypatch):
    monkeypatch.setenv("POKERLAB_LAB_ENABLED", "0")
    app = create_app(lab=LabJobs(workers=0))
    c = TestClient(app, headers=client_headers("a"))
    assert c.get("/api/health").json()["lab"] == "off"
    for method, path in [
        ("get", "/api/lab/strategies"),
        ("get", "/api/lab/experiments"),
        ("get", "/api/lab/experiments/x"),
        ("delete", "/api/lab/experiments/x"),
        ("get", "/api/lab/experiments/x/deals.csv"),
    ]:
        r = getattr(c, method)(path)
        assert r.status_code == 503 and "turned off" in r.json()["detail"], path
    assert c.post("/api/lab/experiments", json=SMALL).status_code == 503
    assert c.post("/api/lab/estimate", json=SMALL).status_code == 503
    assert c.post("/api/sessions", json={}).status_code == 201  # games unaffected


# --------------------------------------------------------------------------- budget


def test_estimated_time_budget_refuses_big_experiments_up_front():
    lab = LabJobs(workers=0, max_seconds=60)
    try:
        big = LabConfig.build(strategies=["advanced", "intermediate"], hands=20_000)
        assert lab.estimate(big) > 60
        with pytest.raises(OverBudget, match="estimated to take"):
            lab.submit(big, "a")
        assert lab.list("a") == []  # nothing queued
        assert lab.submit(LabConfig.build(**SMALL), "a")["id"]
    finally:
        lab.shutdown()


def test_budget_over_http_and_in_the_estimate():
    app = create_app(lab=LabJobs(workers=0, max_seconds=60))
    c = TestClient(app, headers=client_headers("a"))
    big = {"strategies": ["advanced", "intermediate"], "hands": 20_000}
    est = c.post("/api/lab/estimate", json=big).json()
    assert est["max_seconds"] == 60 and est["estimate_seconds"] > 60
    assert c.get("/api/lab/strategies").json()["limits"]["max_seconds"] == 60
    assert c.get("/api/lab/strategies").json()["limits"]["max_runtime_seconds"] == 120
    r = c.post("/api/lab/experiments", json=big)
    assert r.status_code == 422 and "estimated to take" in r.json()["detail"]
    app.state.lab.shutdown()


def test_the_default_experiment_fits_the_budget_of_the_public_settings():
    """A visitor who just presses Run on a public server must not be refused, and gets the
    10 sessions an adaptive pairing needs for its interval."""
    lab = LabJobs(workers=1, max_seconds=600)
    c = TestClient(create_app(lab=lab, rate_limit=False), headers=client_headers("a"))
    d = c.get("/api/lab/strategies").json()["defaults"]
    cfg = LabConfig.build(**{k: d[k] for k in ("strategies", "hands", "session_hands")})
    assert lab.estimate(cfg) <= 600 and len(cfg.blocks(*cfg.matchups[0])) >= 10
    assert LabJobs(workers=0).default_config().hands == 10_000  # no budget: unchanged


def test_limits_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("POKERLAB_LAB_MAX_SECONDS", "600")
    monkeypatch.delenv("POKERLAB_LAB_MAX_RUNTIME", raising=False)
    lab = LabJobs(workers=0)
    assert (lab.max_seconds, lab.max_runtime) == (600, 1200)  # runtime defaults to 2x
    monkeypatch.setenv("POKERLAB_LAB_MAX_RUNTIME", "900")
    assert LabJobs(workers=0).max_runtime == 900
    monkeypatch.delenv("POKERLAB_LAB_MAX_SECONDS")
    monkeypatch.delenv("POKERLAB_LAB_MAX_RUNTIME")
    assert (LabJobs(workers=0).max_seconds, LabJobs(workers=0).max_runtime) == (None, None)


# --------------------------------------------------------------------------- actual time


def test_a_job_that_outruns_its_estimate_is_stopped_at_the_time_limit(monkeypatch):
    real = J.run_block

    def slow(task):  # every session takes far longer than the model predicts
        time.sleep(0.15)
        return real(task)

    monkeypatch.setattr(J, "run_block", slow)
    lab = LabJobs(workers=0, max_runtime=0.5)
    try:
        cfg = LabConfig.build(**{**SMALL, "hands": 4000, "session_hands": 100})  # 20 sessions
        job = lab.submit(cfg, "a")
        v = _wait(lab, job["id"], "a")
        assert v["status"] == "cancelled" and v["stopped_by"] == "time_limit"
        assert "time limit" in v["error"]
        m = v["report"]["matchups"][0]
        assert not m["complete"] and 0 < m["hands"] < 4000  # finished sessions reported
        # The experiment says it is incomplete, and why, so clients show it as provisional.
        assert v["report"]["complete"] is False and v["report"]["stopped_by"] == "time_limit"
        # A time limit does not fix the sample in advance: no verdict, no p-value.
        assert m["estimate"]["verdict"] == "provisional" and m["estimate"]["p_value"] is None
        # A partial result is never cached, and the next job runs normally.
        again = lab.submit(LabConfig.build(**SMALL), "a")
        assert not again["matchups"][0]["cached"]
        done = _wait(lab, again["id"], "a")
        assert done["status"] == "done" and done["report"]["complete"] is True
        assert done["report"]["stopped_by"] is None
    finally:
        lab.shutdown()


@pytest.mark.parametrize("how", ["time_limit", "user", "user_without_terminate_workers"])
def test_stopping_terminates_sessions_already_running_in_workers(how, monkeypatch):
    """A single session of the slowest pairing runs for minutes; stopping the job (the
    time limit, or the user) must end it at once instead of letting it hold the core.
    The last case runs the fallback used before Python 3.14 (no terminate_workers)."""
    if how == "user_without_terminate_workers":
        from concurrent.futures import ProcessPoolExecutor

        monkeypatch.delattr(ProcessPoolExecutor, "terminate_workers", raising=False)
        how = "user"
    lab = LabJobs(workers=1, max_runtime=3 if how == "time_limit" else None)
    try:
        cfg = LabConfig.build(
            strategies=["advanced", "intermediate"], hands=4000, session_hands=2000
        )
        job = lab.submit(cfg, "a")
        end = time.time() + 30
        while not _workers() and time.time() < end:
            time.sleep(0.1)
        assert _workers(), "the worker never started"
        started = time.time()
        if how == "user":
            time.sleep(2)
            lab.cancel(job["id"], "a")
        v = _wait(lab, job["id"], "a", timeout=30)
        assert v["status"] == "cancelled" and v["stopped_by"] == how
        deadline = time.time() + 10
        while _workers() and time.time() < deadline:
            time.sleep(0.1)
        assert not _workers(), "a worker kept simulating after the job stopped"
        assert time.time() - started < 15
    finally:
        lab.shutdown()


def _workers() -> list:
    return [p for p in multiprocessing.active_children() if p.is_alive()]


def test_workers_run_at_lower_priority():
    pool = J._pool(1, nice=5)
    try:
        assert pool.submit(os.nice, 0).result(timeout=60) >= os.nice(0) + 5
    finally:
        J._stop_pool(pool)


def test_stopping_a_job_does_not_change_later_results():
    """Killing workers mid-session must not leak into the next run: sessions are
    deterministic, so a fresh pool gives exactly the in-process result."""
    lab = LabJobs(workers=1)
    try:
        slow = lab.submit(LabConfig.build(strategies=["advanced", "intermediate"], hands=4000), "a")
        time.sleep(1.5)
        lab.cancel(slow["id"], "a")
        _wait(lab, slow["id"], "a", timeout=30)
        cfg = LabConfig.build(**SMALL)
        v = _wait(lab, lab.submit(cfg, "a")["id"], "a", timeout=120)
        assert v["report"] == J.run(cfg)
    finally:
        lab.shutdown()


def _wait(lab, job_id, owner, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        v = lab.get(job_id, owner)
        if v["status"] not in ("queued", "running"):
            return v
        time.sleep(0.02)
    raise AssertionError("job did not finish")


def test_cancel_after_completion_is_harmless():
    lab = LabJobs(workers=0)
    try:
        v = _wait(lab, lab.submit(LabConfig.build(**SMALL), "a")["id"], "a")
        assert lab.cancel(v["id"], "a")["status"] == "done"
    finally:
        lab.shutdown()


def test_threads_are_not_left_behind():
    before = threading.active_count()
    lab = LabJobs(workers=0)
    _wait(lab, lab.submit(LabConfig.build(**SMALL), "a")["id"], "a")
    lab.shutdown()
    time.sleep(0.2)
    assert threading.active_count() <= before
