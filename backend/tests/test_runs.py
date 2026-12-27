"""Checkpoints: an interrupted experiment or training run ends exactly as if it had not been
interrupted, and nothing is lost, doubled, mixed or concluded too early."""

import json
import os
import signal
import socket
import sqlite3
import subprocess
import sys
import threading
import time

import httpx
import pytest

from pokerlab import runs as R
from pokerlab.cfr import training
from pokerlab.lab import __main__ as cli
from pokerlab.lab import jobs as J
from pokerlab.lab.config import LabConfig
from pokerlab.runs import RunStore

from .helpers import CLIENT

ME, OTHER = "me", "other"
FAST = {"strategies": ["passive", "aggressive"], "hands": 2000, "session_hands": 50, "seed": 5}


@pytest.fixture
def path(tmp_path):
    return str(tmp_path / "runs.sqlite3")


def until(check, seconds=60):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if value := check():
            return value
        time.sleep(0.01)
    raise AssertionError("timed out")


def lab(path, workers=0):
    jobs = J.LabJobs(workers=workers)
    jobs.attach(RunStore(path))
    return jobs


def finish(jobs, job_id):
    return until(lambda: (v := jobs.get(job_id, ME))["status"] not in ("queued", "running") and v)


def interrupt(path, monkeypatch, after=7, config=FAST):
    """Start an experiment and shut the server down after ``after`` sessions."""
    jobs, reached, go = lab(path), threading.Event(), threading.Event()
    real, played = J.run_block, []

    def play(task):
        if len(played) == after:
            reached.set()
            go.wait(10)
        played.append((task.a, task.b, task.session))
        return real(task)

    monkeypatch.setattr(J, "run_block", play)
    job = jobs.submit(LabConfig.build(**config), ME)
    assert reached.wait(60)
    threading.Timer(0.2, go.set).start()
    jobs.shutdown()
    jobs._store.close()
    monkeypatch.setattr(J, "run_block", real)
    return job["id"], played


# --------------------------------------------------------------------------- experiments


@pytest.mark.parametrize(
    "config",
    [
        FAST,
        {**FAST, "mode": "standard"},
        {**FAST, "strategies": ["passive", "aggressive", "random"], "hands": 1000},
        # Learns within a session, so its sessions are the units that must stay whole.
        {**FAST, "strategies": ["intermediate", "random"], "hands": 400},
    ],
)
def test_a_resumed_experiment_gives_the_uninterrupted_result(path, monkeypatch, config):
    cfg = LabConfig.build(**config)
    after = len(J.plan(cfg)) // 2
    job_id, first = interrupt(path, monkeypatch, after, config)
    jobs = lab(path)
    waiting = jobs.get(job_id, ME)
    assert waiting["status"] == "interrupted" and waiting["resumable"]
    assert waiting["progress"]["hands_done"] >= after * 50
    again, real = [], J.run_block

    def play(task):
        again.append((task.a, task.b, task.session))
        return real(task)

    monkeypatch.setattr(J, "run_block", play)
    jobs.resume(job_id, ME)
    done = finish(jobs, job_id)
    assert done["status"] == "done" and done["report"] == J.run(cfg)
    assert done["progress"]["hands_done"] == cfg.total_hands
    # Every session was saved once: only the one cut short may have been played twice.
    assert len(first) + len(again[: len(J.plan(cfg)) - after]) <= len(J.plan(cfg)) + 1
    rows = list(jobs.deals(job_id, ME))
    assert len(rows) == cfg.deals * len(cfg.matchups)
    assert len({tuple(r[:4]) for r in rows}) == len(rows)
    jobs.shutdown()


def test_nothing_is_concluded_before_an_experiment_is_complete(path, monkeypatch):
    job_id, _ = interrupt(path, monkeypatch)
    jobs = lab(path)
    view = jobs.get(job_id, ME)
    assert view["report"] is None
    assert not any("estimate" in m or "live" in m for m in view["matchups"])
    assert jobs.deals(job_id, ME) is None


def test_a_finished_experiment_survives_a_restart_with_its_report_and_deals(path):
    jobs = lab(path)
    job = finish(jobs, jobs.submit(LabConfig.build(**FAST), ME)["id"])
    rows = list(jobs.deals(job["id"], ME))
    jobs.shutdown()
    again = lab(path)
    view = again.get(job["id"], ME)
    assert view["status"] == "done" and view["report"] == json.loads(json.dumps(job["report"]))
    assert list(again.deals(job["id"], ME)) == rows
    assert view["matchups"][0]["estimate"] == job["matchups"][0]["estimate"]
    with pytest.raises(J.NotResumable):
        again.resume(job["id"], ME)


def test_a_stopped_experiment_is_final(path, monkeypatch):
    gate = threading.Event()
    real = J.run_block
    monkeypatch.setattr(J, "run_block", lambda t: (gate.wait(0.05), real(t))[1])
    jobs = lab(path)
    job = jobs.submit(LabConfig.build(**FAST), ME)
    until(lambda: jobs.get(job["id"], ME)["progress"]["hands_done"])
    jobs.cancel(job["id"], ME)
    view = finish(jobs, job["id"])
    assert view["status"] == "cancelled" and view["stopped_by"] == "user"
    assert jobs._store.load(J.KIND) == []


def test_only_the_owner_resumes_or_discards(path, monkeypatch):
    job_id, _ = interrupt(path, monkeypatch)
    jobs = lab(path)
    assert jobs.resume(job_id, OTHER) is None and jobs.cancel(job_id, OTHER) is None
    assert jobs.list(OTHER) == [] and len(jobs.list(ME)) == 1
    assert jobs.cancel(job_id, ME)["status"] == "discarded"
    assert jobs.list(ME) == [] and lab(path).list(ME) == []
    assert jobs._store._db.execute("SELECT count(*) FROM parts").fetchone() == (0,)


def test_another_version_does_not_continue_a_run(path, monkeypatch):
    job_id, _ = interrupt(path, monkeypatch)
    monkeypatch.setattr(R, "fingerprint", lambda: "newer")
    jobs = lab(path)
    assert jobs.get(job_id, ME)["resumable"] is False
    with pytest.raises(J.NotResumable, match="another version"):
        jobs.resume(job_id, ME)
    assert jobs.cancel(job_id, ME)["status"] == "discarded"


def test_damaged_sessions_are_played_again(path, monkeypatch):
    job_id, _ = interrupt(path, monkeypatch)
    db = sqlite3.connect(path)
    db.execute("UPDATE parts SET data = X'00' WHERE part = 1")
    # Intact, but filed under another session's number.
    db.execute("UPDATE parts SET data = (SELECT data FROM parts WHERE part = 3) WHERE part = 2")
    db.commit()
    db.close()
    store = RunStore(path)
    wrong = store.parts(job_id)[3]
    assert sorted(store.parts(job_id))[:3] == [0, 3, 4]
    assert store.add_part(job_id, 1, 100, wrong)  # right checksum, wrong session
    store.close()
    jobs = lab(path)
    jobs.resume(job_id, ME)
    cfg = LabConfig.build(**FAST)
    assert finish(jobs, job_id)["report"] == J.run(cfg)
    assert len(jobs._store.parts(job_id)) == len(J.plan(cfg))


def test_the_time_limit_counts_the_time_before_an_interruption(path, monkeypatch):
    job_id, _ = interrupt(path, monkeypatch)
    jobs = J.LabJobs(workers=0, max_runtime=100)
    store = RunStore(path)
    r = store.load(J.KIND)[0]
    store.save(J.KIND, r.id, r.owner, r.created, {**r.meta, "elapsed": 101.0})
    jobs.attach(store)
    jobs.resume(job_id, ME)
    view = finish(jobs, job_id)
    assert view["stopped_by"] == "time_limit" and view["report"]["complete"] is False


def test_the_command_line_continues_from_its_file(path, monkeypatch, capsys):
    args = ["passive", "aggressive", "--hands", "2000", "--session", "50", "--workers", "0"]
    real, played = J.run_block, []

    def play(task):
        if len(played) == 5:
            raise KeyboardInterrupt
        played.append(task.session)
        return real(task)

    monkeypatch.setattr(J, "run_block", play)
    with pytest.raises(KeyboardInterrupt):
        cli.main([*args, "--checkpoint", path])
    monkeypatch.setattr(J, "run_block", lambda t: (played.append(t.session), real(t))[1])
    assert cli.main([*args, "--checkpoint", path]) == 0
    resumed = capsys.readouterr().out
    assert sorted(played) == list(range(20))  # each session exactly once
    monkeypatch.setattr(J, "run_block", real)
    assert cli.main(args) == 0
    assert capsys.readouterr().out == resumed
    assert RunStore(path).load("cli") == []  # nothing left behind


# --------------------------------------------------------------------------- training


def strategies(run):
    return [{k: v for k, v in c.items() if k != "seconds"} for c in run["checkpoints"]]


@pytest.mark.parametrize("algorithm", list(training.ITERATION_LIMITS))
def test_resumed_training_gives_identical_strategies(algorithm):
    n = 3000 if algorithm in ("external", "outcome") else 600
    whole = list(training.train(algorithm, n, 11))
    states: list = []
    calls = iter(range(10**9))
    part = list(training.train(algorithm, n, 11, lambda: next(calls) >= 13, None, states.append))
    assert 0 < len(part) < len(whole)
    state = json.loads(json.dumps(states[-1]))  # as it comes back from the disk
    rest = list(training.train(algorithm, n, 11, state=state))
    assert (
        strategies({"checkpoints": part + [c for c in rest if c not in part]})[-1]
        == (strategies({"checkpoints": whole})[-1])
    )
    joined = {c["iterations"]: c for c in strategies({"checkpoints": part + rest})}
    assert list(joined.values()) == strategies({"checkpoints": whole})


def trainer(path):
    t = training.TrainingRuns()
    t.attach(RunStore(path))
    return t


def test_training_resumes_after_a_restart(path):
    t = trainer(path)
    run = t.start(ME, "outcome", 500_000, 3)
    until(lambda: len(t.get(run["id"], ME)["checkpoints"]) > 3)
    t.shutdown()
    t._store.close()
    t = trainer(path)
    view = t.get(run["id"], ME)
    assert view["status"] == "interrupted" and view["resumable"]
    assert t.resume(run["id"], OTHER) is None
    t.resume(run["id"], ME)
    with pytest.raises(training.NotResumable):
        t.resume(run["id"], ME)
    done = until(lambda: (v := t.get(run["id"], ME))["status"] == "done" and v)
    plain = training.TrainingRuns()
    other = plain.start(ME, "outcome", 500_000, 3)
    whole = until(lambda: (v := plain.get(other["id"], ME))["status"] == "done" and v)
    assert strategies(done) == strategies(whole)
    t.shutdown()
    t = trainer(path)  # finished runs stay as well
    assert strategies(t.get(run["id"], ME)) == strategies(whole)
    assert t.stop(run["id"], ME)["status"] == "done"


def test_training_that_was_stopped_or_discarded_stays_gone(path):
    t = trainer(path)
    run = t.start(ME, "outcome", 500_000, 3)
    until(lambda: t.get(run["id"], ME)["checkpoints"])
    assert t.stop(run["id"], ME)["status"] == "stopped"
    assert t._store.load(training.KIND) == []
    run = t.start(ME, "outcome", 500_000, 3)
    t.shutdown()
    t = trainer(path)
    assert t.stop(run["id"], ME)["status"] == "discarded"
    assert t.get(run["id"], ME) is None and t._store.load(training.KIND) == []


# --------------------------------------------------------------------------- the store


def test_the_store_is_bounded_and_spares_running_work(path, monkeypatch):
    s = RunStore(path)
    now = time.time()
    for i in range(R.KEEP + 5):
        s.save("lab", f"r{i}", ME, now + i, {})
    s.save("lab", "theirs", OTHER, now, {})
    assert set(s.prune("lab", ["r0"])) == {"r1", "r2", "r3", "r4"}
    monkeypatch.setattr(R, "MAX_BYTES", 40_000)
    for i in range(5, 15):
        s.add_part(f"r{i}", 0, 1, os.urandom(5000).hex())
    s.prune("lab", ["r0"])
    left = [r.id for r in s.load("lab")]
    assert "r0" in left and "r14" in left and "r5" not in left
    s._db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    assert os.path.getsize(path) < 120_000  # the file shrinks too
    s.save("lab", "old", ME, now - 31 * 86400, {})
    assert s.prune("lab", ["r0"]) == ["old"]


def test_parts_are_added_once_and_never_to_a_discarded_run(path):
    s = RunStore(path)
    s.save("lab", "r", ME, 1.0, {})
    assert s.add_part("r", 0, 10, "first") and not s.add_part("r", 0, 10, "second")
    assert s.parts("r") == {0: "first"} and s.load("lab")[0].units == 10
    s.delete("r")
    assert not s.add_part("r", 1, 10, "late") and not s.update("lab", "r", ME, 1.0, {})
    assert s.load("lab") == [] and s.parts("r") == {}


def test_damage_is_contained(path, caplog):
    s = RunStore(path)
    s.save("lab", "good", ME, 1.0, {"x": 1})
    s.save("lab", "bad", ME, 2.0, {"x": 2})
    s._db.execute("UPDATE runs SET created = 3.0 WHERE id = 'bad'")
    assert [r.id for r in s.load("lab")] == ["good"]
    s.close()
    assert s.load("lab") == () and not s.save("lab", "x", ME, 1.0, {})  # closed: no exception
    with open(path, "wb") as f:
        f.write(b"not a database" * 100)
    s = RunStore(path)
    assert s.available and s.load("lab") == [] and os.path.exists(path + ".damaged")


def test_unusable_storage_does_not_stop_an_experiment(tmp_path):
    (tmp_path / "file").write_text("x")
    jobs = lab(str(tmp_path / "file" / "runs.sqlite3"))
    job = jobs.submit(LabConfig.build(**{**FAST, "hands": 200}), ME)
    assert finish(jobs, job["id"])["status"] == "done"


# --------------------------------------------------------------------------- the real thing


def serve(tmp_path):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = {**os.environ, "POKERLAB_DATA_DIR": str(tmp_path), "POKERLAB_PORT": str(port),
           "POKERLAB_LAB_WORKERS": "1"}  # fmt: skip
    del env["POKERLAB_DB"]
    p = subprocess.Popen(
        [sys.executable, "-m", "pokerlab"],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    c = httpx.Client(base_url=f"http://127.0.0.1:{port}", headers=CLIENT, timeout=30)

    def up():
        try:
            return c.get("/api/health").status_code == 200
        except httpx.TransportError:
            return False

    until(up)
    return p, c


def test_a_killed_server_continues_both_kinds_of_run(tmp_path):
    config = {"strategies": ["intermediate", "random"], "hands": 1200, "session_hands": 50}
    p, c = serve(tmp_path)
    try:
        job = c.post("/api/lab/experiments", json={**config, "seed": 9}).json()["id"]
        until(lambda: c.get(f"/api/lab/experiments/{job}").json()["progress"]["hands_done"] > 100)
        spec = {"algorithm": "external", "iterations": 500_000, "seed": 2}
        run = c.post("/api/kuhn/runs", json=spec).json()["id"]
        until(lambda: len(c.get(f"/api/kuhn/runs/{run}").json()["checkpoints"]) > 3)
    finally:
        p.send_signal(signal.SIGKILL)
        p.wait()
    p, c = serve(tmp_path)
    try:
        lab_url, kuhn_url = f"/api/lab/experiments/{job}", f"/api/kuhn/runs/{run}"
        assert c.get(lab_url).json()["status"] == "interrupted"
        assert c.get(kuhn_url).json()["status"] == "interrupted"
        stranger = {"X-PokerLab-Client": "z" * 40}
        assert c.post(f"{lab_url}/resume", headers=stranger).status_code == 404
        assert c.post(f"{lab_url}/resume").status_code == 202
        assert c.post(f"{lab_url}/resume").status_code == 409
        assert c.post(f"{kuhn_url}/resume").status_code == 202
        done = until(lambda: (v := c.get(lab_url).json())["status"] == "done" and v)
        trained = until(lambda: (v := c.get(kuhn_url).json())["status"] == "done" and v)
    finally:
        p.terminate()
        p.wait()
    whole = J.run(LabConfig.build(**config, seed=9))
    assert done["report"] == json.loads(json.dumps(whole))
    assert strategies(trained) == strategies(
        {"checkpoints": list(training.train("external", 500_000, 2))}
    )


def test_training_cut_off_before_its_first_state_starts_over_without_duplicates(path):
    t = trainer(path)
    run = t.start(ME, "external", 20_000, 3)
    whole = until(lambda: (v := t.get(run["id"], ME))["status"] == "done" and v)
    r = t._store.load(training.KIND)[0]
    t.shutdown()
    store = RunStore(path)
    state = {"checkpoints": r.state["checkpoints"][:4], "train": None}
    meta = {**r.meta, "status": "unfinished"}
    assert store.save(training.KIND, r.id, r.owner, r.created, meta, state)
    t = training.TrainingRuns()
    t.attach(store)
    assert t.resume(run["id"], ME)
    done = until(lambda: (v := t.get(run["id"], ME))["status"] == "done" and v)
    assert strategies(done) == strategies(whole)
