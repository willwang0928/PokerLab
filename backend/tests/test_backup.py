"""Backups of the progress database: taken while the server writes, verified by
restoring them, pruned, and restored over a live-looking database without losing it."""

from __future__ import annotations

import gzip
import os
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from pokerlab import backup as B
from pokerlab import storage as S
from pokerlab.api.app import create_app

from .helpers import CLIENT
from .test_storage import answer, decision


@pytest.fixture
def db(tmp_path):
    path = str(tmp_path / "data" / "pokerlab.sqlite3")
    store = S.ProgressStore(path)
    key, profile = store.create_profile("Ana")
    store.add(profile, {"answers": [answer(i) for i in range(50)], "decisions": [decision(0)]})
    yield path, store, key, profile
    store.close()


def test_a_backup_restores_to_exactly_the_same_progress(db, tmp_path):
    path, store, key, profile = db
    r = B.create(path, tmp_path / "bk")
    assert r["counts"] == {
        "profiles": 1,
        "answers": 50,
        "decisions": 1,
        "hands": 0,
        "decision_log": 0,
        "kuhn_hands": 0,
        "kuhn_strategies": 0,
    }
    assert Path(r["file"]).name.startswith("pokerlab-") and r["file"].endswith(".sqlite3.gz")
    before = store.records(profile, 1000)
    store.close()

    # Disaster: the database is lost. Restore the backup and open it as the server does.
    for f in Path(path).parent.glob("pokerlab.sqlite3*"):
        f.unlink()
    B.restore(r["file"], path)
    again = S.ProgressStore(path)
    try:
        assert again.records(again.profile(key), 1000) == before  # the same key works
    finally:
        again.close()


def test_restoring_keeps_the_database_it_replaces(db, tmp_path):
    path, store, key, profile = db
    r = B.create(path, tmp_path / "bk")
    store.add(profile, {"answers": [answer(999)]})  # written after the backup
    store.close()
    out = B.restore(r["file"], path)
    assert out["previous"] and all(Path(p).exists() for p in out["previous"])
    restored = S.ProgressStore(path)
    assert restored.counts(restored.profile(key))["answers"] == 50
    restored.close()
    # The replaced file still has the newer record, so the restore can be undone.
    aside = next(p for p in out["previous"] if p.split(".before-restore-")[0].endswith("sqlite3"))
    old = S.ProgressStore(aside)
    assert old.counts(old.profile(key))["answers"] == 51
    old.close()


def test_backups_are_consistent_while_the_server_writes(db, tmp_path):
    path, store, key, profile = db
    stop = threading.Event()

    def writer():
        i = 1000
        while not stop.is_set():
            store.add(profile, {"answers": [answer(i), answer(i + 1)]})  # pairs, atomically
            i += 2

    t = threading.Thread(target=writer)
    t.start()
    try:
        results = [B.create(path, tmp_path / "bk", keep=50) for _ in range(5)]
    finally:
        stop.set()
        t.join()
    for r in results:
        assert r["counts"]["answers"] % 2 == 0  # never half of a transaction
        assert B.verify(r["file"])["counts"] == r["counts"]


def test_old_backups_are_pruned(db, tmp_path):
    path, *_ = db
    for _ in range(5):
        B.create(path, tmp_path / "bk", keep=3)
    assert len(B.backups(tmp_path / "bk")) == 3


def test_damaged_or_missing_backups_are_refused(db, tmp_path):
    path, store, key, profile = db
    good = Path(B.create(path, tmp_path / "bk")["file"])
    truncated = tmp_path / "bk" / "pokerlab-truncated.sqlite3.gz"
    truncated.write_bytes(good.read_bytes()[: good.stat().st_size // 2])
    garbage = tmp_path / "bk" / "pokerlab-garbage.sqlite3.gz"
    garbage.write_bytes(gzip.compress(b"not a database" * 100))
    for bad in (truncated, garbage):
        with pytest.raises(B.BackupError):
            B.verify(bad)
        with pytest.raises(B.BackupError):
            B.restore(bad, path)  # refused before anything is touched
    assert store.counts(profile)["answers"] == 50
    with pytest.raises(B.BackupError, match="no database"):
        B.create(str(tmp_path / "missing.sqlite3"), tmp_path / "bk")
    assert not (tmp_path / "missing.sqlite3").exists()  # not created by the attempt


def test_progress_saved_over_http_survives_backup_and_restore(tmp_path):
    """End to end: progress saved through the API, backed up, lost, restored."""
    path = str(tmp_path / "pokerlab.sqlite3")
    c = TestClient(create_app(progress=S.ProgressStore(path)), headers=CLIENT)
    key = c.post("/api/profiles", json={"name": "Bo"}).json()["key"]
    auth = {"Authorization": f"Bearer {key}"}
    c.post("/api/profile/records", json={"answers": [answer(1), answer(2)]}, headers=auth)
    bk = B.create(path, tmp_path / "bk")
    c.app.state.progress.close()
    Path(path).unlink()
    B.restore(bk["file"], path)
    c2 = TestClient(create_app(progress=S.ProgressStore(path)), headers=CLIENT)
    got = c2.get("/api/profile/records", headers=auth).json()
    assert [a["id"] for a in got["answers"]] == ["a1", "a2"]


def test_the_command_line(db, tmp_path, capsys):
    path, *_ = db
    assert B.main(["create", "--db", path, "--dir", str(tmp_path / "bk")]) == 0
    file = capsys.readouterr().out.split()[0]
    assert B.main(["verify", file]) == 0 and "ok" in capsys.readouterr().out
    assert B.main(["list", "--dir", str(tmp_path / "bk")]) == 0
    assert B.main(["verify", str(tmp_path / "nope.sqlite3.gz")]) == 1


def test_a_stale_or_missing_backup_fails_the_freshness_check(db, tmp_path, capsys):
    path, *_ = db
    bk = tmp_path / "bk"
    assert B.main(["fresh", "--dir", str(bk)]) == 1 and "no backup yet" in capsys.readouterr().err
    file = B.create(path, bk)["file"]
    assert B.main(["fresh", "--dir", str(bk)]) == 0
    old = time.time() - 30 * 3600
    os.utime(file, (old, old))
    assert B.main(["fresh", "--dir", str(bk)]) == 1 and "30 h old" in capsys.readouterr().err


def test_the_loop_retries_soon_until_there_is_a_database(tmp_path, monkeypatch):
    """On a new server the backup job can start before the database exists; it must not
    wait a whole day for its first backup."""
    path, waits = tmp_path / "pokerlab.sqlite3", []

    class Stop(Exception):
        pass

    def sleep(seconds):
        waits.append(seconds)
        if len(waits) == 1:
            S.ProgressStore(str(path)).close()
        else:
            raise Stop

    monkeypatch.setattr(B.time, "sleep", sleep)
    with pytest.raises(Stop):
        B.loop(str(path), tmp_path / "bk", keep=3, every=86400)
    assert waits == [B.RETRY, 86400] and len(B.backups(tmp_path / "bk")) == 1
