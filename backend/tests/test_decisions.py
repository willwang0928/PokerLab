"""The decision log: what is captured, what must never be in it, and that it survives."""

from __future__ import annotations

import io
import json
import os
import random
import signal
import socket
import sqlite3
import subprocess
import sys
import time
import zipfile

import httpx
import pytest
from fastapi.testclient import TestClient

from pokerlab import backup, decisions
from pokerlab import storage as S
from pokerlab.api.app import create_app
from pokerlab.engine import Action, ActionType
from pokerlab.session import AI, HUMAN, HeadsUpSession, SessionConfig, SessionStatus

from .helpers import CLIENT


@pytest.fixture
def db_path(tmp_path):
    return str(tmp_path / "data" / "pokerlab.sqlite3")


def client_for(path: str) -> TestClient:
    return TestClient(create_app(progress=S.ProgressStore(path), allow_seed=True), headers=CLIENT)


def profile(c: TestClient) -> dict:
    return {
        "Authorization": f"Bearer {c.post('/api/profiles', json={'name': 'Ana'}).json()['key']}"
    }


def deal(c: TestClient, seed: int = 3) -> tuple[str, dict]:
    """A new game whose first hand waits for the player."""
    body = {"seed": seed, "difficulty": "beginner"}
    sid = c.post("/api/sessions", json=body).json()["state"]["session_id"]
    while True:
        state = c.post(f"/api/sessions/{sid}/hands").json()["state"]
        if state["legal"]:
            return sid, state


def move(state: dict) -> dict:
    return {"action": "check" if state["legal"]["can_check"] else "call"}


def finish(c: TestClient, sid: str, state: dict, headers: dict) -> int:
    n = 0
    while state["legal"]:
        r = c.post(f"/api/sessions/{sid}/actions", json=move(state), headers=headers)
        state, n = r.json()["state"], n + 1
    return n


def data_of(path: str) -> list[dict]:
    con = sqlite3.connect(path)
    rows = con.execute("SELECT data FROM decision_log ORDER BY id").fetchall()
    con.close()
    return [json.loads(r[0]) for r in rows]


def random_session(seed: int, hands: int = 12):
    """Play random legal moves; yields each finished hand's live rows and its record."""
    rng = random.Random(seed)
    s = HeadsUpSession(SessionConfig(starting_stack=300, difficulty="beginner"), seed=seed)
    s.coach.iterations = 50
    for _ in range(hands):
        if s.status == SessionStatus.GAME_OVER:
            return
        s.start_hand()
        rows = []
        while s.status == SessionStatus.IN_HAND:
            la = s.hand.legal_actions()
            options = [Action.check()] if la.can_check else [Action.fold(), Action.call()]
            if la.can_raise:
                options.append(Action(la.raise_type, rng.randint(la.min_raise_to, la.max_raise_to)))
                options.append(Action(ActionType.ALL_IN))
            hole = [c.code for c in s.hand.players[AI].hole]
            s.act(rng.choice(options))
            rows.append((s.last_decision, hole))
        yield rows, json.loads(json.dumps(s.hand_record(s.hand_number)))


# ----------------------------------------------------------------- content


def test_live_rows_equal_the_rows_rebuilt_from_the_finished_hand():
    """Two independent routes to the same data: so a row holds nothing from later on."""
    seen = 0
    for live, record in (x for seed in range(8) for x in random_session(seed)):
        rebuilt = decisions.from_record(record)
        assert len(rebuilt) == len(live)
        for (a, _), b in zip(live, rebuilt, strict=True):
            a = json.loads(json.dumps(a))
            assert a["source"] == "live" and b["source"] == "hand"
            assert {k: v for k, v in a.items() if k not in ("t", "source")} == {
                k: v for k, v in b.items() if k not in ("t", "source")
            }
            seen += 1
    assert seen > 40


def test_rows_never_contain_the_opponents_cards_or_the_result():
    known = {
        "v", "id", "hand_id", "session", "hand_number", "index", "t", "source", "split",
        "difficulty", "adaptive", "spot", "street", "position", "pot", "to_call", "stack",
        "opponent_stack", "legal", "action",
    }  # fmt: skip
    for seed in range(3):
        for live, _ in random_session(seed, 6):
            for row, hole in live:
                assert set(row) == known
                cards = row["spot"]["hero"] + row["spot"]["board"]
                assert not any(c in cards for c in hole)
                assert (
                    len(row["spot"]["board"])
                    == 2 * {"preflop": 0, "flop": 3, "turn": 4, "river": 5}[row["street"]]
                )


def test_the_action_taken_is_one_of_the_legal_ones():
    for live, _ in random_session(9):
        for row, _ in live:
            a, legal = row["action"], row["legal"]
            if a["type"] in ("bet", "raise"):
                assert legal["raise"]["min"] <= a["amount"] <= legal["raise"]["max"]
                assert a["type"] == legal["raise"]["type"]
            elif a["type"] == "call":
                assert a["amount"] == legal["call"] == row["to_call"]
            else:
                assert legal[a["type"]]


def test_an_illegal_move_is_not_a_decision():
    s = HeadsUpSession(SessionConfig(difficulty="beginner"), seed=1)
    while not (s.hand and s.hand.to_act == HUMAN):
        s.start_hand()
    with pytest.raises(ValueError):
        s.act(Action.raise_to(10**6))
    assert s.last_decision is None
    s.act(Action.fold() if s.hand.legal_actions().can_fold else Action.check())
    assert s.last_decision["index"] == 0


# ----------------------------------------------------------------- saving


def test_each_move_is_saved_at_once_and_once(db_path):
    c = client_for(db_path)
    h = profile(c)
    sid, state = deal(c)
    c.post(f"/api/sessions/{sid}/actions", json=move(state), headers=h)
    assert len(data_of(db_path)) == 1  # the hand is still being played
    state = c.get(f"/api/sessions/{sid}").json()
    n = 1 + finish(c, sid, state, h)
    number = c.get(f"/api/sessions/{sid}").json()["hand_number"]
    record = c.get(f"/api/sessions/{sid}/hands/{number}/record").json()
    for _ in range(2):  # saving the hand (even twice) adds nothing that is already there
        c.post("/api/profile/hands", json={"hands": [record]}, headers=h)
    rows = data_of(db_path)
    assert len(rows) == n and {r["source"] for r in rows} == {"live"}
    got = c.get("/api/profile/decisions", headers=h).json()
    assert (got["decisions"], got["hands"], got["unfinished_hands"]) == (n, 1, 0)


def test_missing_decisions_are_filled_in_from_the_finished_hand(db_path):
    c = client_for(db_path)
    h = profile(c)
    sid, state = deal(c)
    n = finish(c, sid, state, {})  # played before there was a profile key
    assert data_of(db_path) == []
    number = c.get(f"/api/sessions/{sid}").json()["hand_number"]
    record = c.get(f"/api/sessions/{sid}/hands/{number}/record").json()
    c.post("/api/profile/hands", json={"hands": [record]}, headers=h)
    rows = data_of(db_path)
    assert len(rows) == n and {r["source"] for r in rows} == {"hand"}


def test_play_goes_on_when_the_log_cannot_be_written(db_path, monkeypatch):
    c = client_for(db_path)
    h = profile(c)
    sid, state = deal(c)
    assert c.post(f"/api/sessions/{sid}/actions", json=move(state),
                  headers={"Authorization": "Bearer wrong"}).status_code == 200  # fmt: skip

    def full(*_):
        raise sqlite3.OperationalError("database or disk is full")

    monkeypatch.setattr(S.ProgressStore, "log_decisions", full)
    sid, state = deal(c, 5)
    assert c.post(f"/api/sessions/{sid}/actions", json=move(state), headers=h).status_code == 200


def test_the_limit_keeps_old_rows_and_reports_full(db_path, monkeypatch):
    monkeypatch.setattr(S, "MAX_DECISION_LOG", 3)
    store = S.ProgressStore(db_path)
    _, p = store.create_profile("Ana")
    rows = [r for live, _ in random_session(1, 6) for r, _ in live][:5]
    assert store.log_decisions(p, rows) == 3
    assert store.log_decisions(p, rows) == 0
    stats = store.decision_stats(p)
    assert stats["decisions"] == 3 and stats["full"]


def test_profiles_are_separate_and_deletion_is_complete(db_path):
    store = S.ProgressStore(db_path)
    _, a = store.create_profile("Ana")
    rows = [r for live, _ in random_session(2, 4) for r, _ in live]
    store.log_decisions(a, rows)
    store.delete_profile(a)
    _, b = store.create_profile("Ben")
    assert b.id == a.id  # SQLite reuses the id: a late write must not reach the new profile
    assert store.log_decisions(a, rows) == 0
    assert store.decision_stats(b)["decisions"] == 0


def test_a_killed_server_keeps_every_answered_move(tmp_path):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = {**os.environ, "POKERLAB_DATA_DIR": str(tmp_path), "POKERLAB_PORT": str(port),
           "POKERLAB_ALLOW_SEED": "1"}  # fmt: skip
    del env["POKERLAB_DB"]  # the test suite's in-memory database (see conftest.py)
    p = subprocess.Popen([sys.executable, "-m", "pokerlab"], env=env, stderr=subprocess.DEVNULL)
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", headers=CLIENT, timeout=30) as c:
            for _ in range(200):
                try:
                    c.get("/api/health")
                    break
                except httpx.TransportError:
                    time.sleep(0.1)
            h = profile(c)
            sid, state = deal(c)
            r = c.post(f"/api/sessions/{sid}/actions", json=move(state), headers=h)
            assert r.status_code == 200
    finally:
        p.send_signal(signal.SIGKILL)
        p.wait()
    c = client_for(str(tmp_path / "pokerlab.sqlite3"))
    got = c.get("/api/profile/decisions", headers=h).json()
    assert got.get("decisions") == 1, got


# ----------------------------------------------------------------- upgrade and backups


def old_database(path: str, records: list[dict]) -> str:
    """A schema-2 database (v0.5.0 as first installed) holding ``records``."""
    from pokerlab.history import summarize

    store = S.ProgressStore(path)
    key, p = store.create_profile("Ana")
    store.add_hands(p, [(r, summarize(r)) for r in records])
    store.close()
    con = sqlite3.connect(path)
    con.execute("DROP TABLE decision_log")
    con.execute("UPDATE meta SET value = '2' WHERE key = 'schema_version'")
    con.commit()
    con.close()
    return key


def test_an_older_database_gets_rows_for_its_saved_hands(db_path):
    hands = list(random_session(4, 6))
    records = [r for _, r in hands]
    key = old_database(db_path, records)
    con = sqlite3.connect(db_path)
    con.execute(
        "INSERT INTO hands SELECT profile_id, 'hdamaged0', t, '{}', '{}' FROM hands LIMIT 1"
    )
    con.commit()
    before = con.execute("SELECT id, data, summary FROM hands ORDER BY id").fetchall()
    con.close()
    store = S.ProgressStore(db_path)  # one unreadable hand does not stop the upgrade
    p = store.profile(key)
    assert store.decision_stats(p)["decisions"] == sum(len(live) for live, _ in hands)
    store.close()
    con = sqlite3.connect(db_path)
    assert con.execute("SELECT id, data, summary FROM hands ORDER BY id").fetchall() == before


def test_an_interrupted_upgrade_changes_nothing_and_can_be_repeated(db_path, monkeypatch):
    records = [r for _, r in random_session(4, 3)]
    key = old_database(db_path, records)

    def crash(_):
        raise sqlite3.OperationalError("disk I/O error")

    with monkeypatch.context() as m:
        m.setattr(decisions, "rows_of", crash)
        assert not S.ProgressStore(db_path).available
    con = sqlite3.connect(db_path)
    assert con.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone() == ("2",)
    con.close()
    store = S.ProgressStore(db_path)
    assert store.decision_stats(store.profile(key))["decisions"] > 0


def test_automatic_backups_when_due_and_a_clean_shutdown(tmp_path, monkeypatch):
    path = tmp_path / "pokerlab.sqlite3"
    monkeypatch.setenv("POKERLAB_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("POKERLAB_AUTO_BACKUP_HOURS", "24")
    monkeypatch.delenv("POKERLAB_DB", raising=False)
    monkeypatch.delenv("POKERLAB_BACKUP_DIR", raising=False)
    for _ in range(2):  # the second start is too soon for another backup
        with TestClient(create_app(), headers=CLIENT) as c:
            profile(c)
            for _ in range(100):
                if backup.backups(tmp_path / "backups"):
                    break
                time.sleep(0.05)
        assert len(backup.backups(tmp_path / "backups")) == 1
        assert not path.with_name(path.name + "-wal").exists()  # folded into the file
    auto = backup.AutoBackup(str(path), every=0, keep=2)
    assert [auto.check() for _ in range(3)] == [True] * 3
    assert len(backup.backups(tmp_path / "backups")) == 2


# ----------------------------------------------------------------- splits, export, tendencies


def test_a_session_is_never_in_both_splits():
    names = [f"session-{i}" for i in range(5000)]
    share = sum(decisions.split_of(n) == "evaluation" for n in names) / len(names)
    assert 0.17 < share < 0.23
    # Fixed for good: a different answer would move existing data between the splits.
    first = "".join("01"[decisions.split_of(n) == "evaluation"] for n in names[:12])
    assert first == "001000000001"


def test_export_separates_splits_and_results(db_path, tmp_path):
    store = S.ProgressStore(db_path)
    _, p = store.create_profile("Ana Secret")
    from pokerlab.history import summarize

    seeds = range(8)
    for seed in seeds:
        for live, record in random_session(seed, 3):
            store.add_hands(p, [(record, summarize(record))])
            store.log_decisions(p, [r for r, _ in live])
    unfinished = next(iter(random_session(99, 1)))[0][:1]
    store.log_decisions(p, [r for r, _ in unfinished])
    out = io.BytesIO()
    manifest = decisions.write_zip(store, p, out)
    z = zipfile.ZipFile(out)
    assert z.testzip() is None
    rows = {n: [json.loads(x) for x in z.read(n).splitlines()] for n in manifest["files"]}
    d = {s: rows[f"decisions.{s}.jsonl"] for s in decisions.SPLITS}
    o = {s: rows[f"outcomes.{s}.jsonl"] for s in decisions.SPLITS}
    total = sum(map(len, d.values()))
    assert total == store.decision_stats(p)["decisions"]
    sessions = [{r["session"] for r in d[s]} for s in decisions.SPLITS]
    assert not sessions[0] & sessions[1]
    for s in decisions.SPLITS:
        assert all(r["split"] == s for r in d[s])
        assert {x["hand_id"] for x in o[s]} <= {r["hand_id"] for r in d[s]}
        assert not any("net" in k for r in d[s] for k in r)
    everything = [r for s in decisions.SPLITS for r in d[s]]
    reviewed = [r for r in everything if r["estimates"]]
    assert len(everything) - len(reviewed) == 1  # only the unfinished hand has none
    for r in reviewed:
        e = r["estimates"]
        assert e["confidence"] in ("low", "medium", "high") and e["method"] and e["app_version"]
    assert b"Ana Secret" not in out.getvalue() + b"".join(z.read(n) for n in z.namelist())
    # The command line writes the same data.
    assert decisions.main(["export", "--db", db_path, "--out", str(tmp_path / "x")]) == 0
    (file,) = (tmp_path / "x").iterdir()
    again = zipfile.ZipFile(file)
    assert all(again.read(n) == z.read(n) for n in manifest["files"])


def test_export_over_http_needs_the_key(db_path):
    c = client_for(db_path)
    h = profile(c)
    assert c.get("/api/profile/decisions/export").status_code == 401
    r = c.get("/api/profile/decisions/export", headers=h)
    assert r.status_code == 200
    names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert "manifest.json" in names and "README.txt" in names


def test_tendencies_count_and_hold_back_on_small_samples():
    def row(t, kind, to_call=10, street="flop"):
        return {"t": t, "street": street, "to_call": to_call, "action": {"type": kind}}

    rows = [row(i, "fold" if i < 40 else "call") for i in range(80)] + [row(1, "bet", 0)]
    facing, free = decisions.tendencies(reversed(rows))
    assert facing["situation"] == "postflop, facing a bet" and facing["enough"]
    fold = facing["actions"]["fold"]
    assert (fold["count"], fold["rate"], fold["earlier"], fold["recent"]) == (40, 0.5, 1.0, 0.0)
    assert fold["low"] == pytest.approx(0.393, abs=1e-3)  # Wilson, from published tables
    assert not free["enough"] and free["actions"]["raise"]["recent"] is None
