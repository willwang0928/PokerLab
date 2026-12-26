"""Backups of the progress database, and restoring them: ``python -m pokerlab.backup``.

**What is backed up.** Only the SQLite progress database (profiles, training answers,
graded decisions, hand histories, the decision log,
Kuhn poker hands and strategies). Live games and Lab experiments are in
memory and are not meant to survive a restart (see ``docs/deployment.md``).

**How.** SQLite's online backup API copies a consistent snapshot while the server keeps
running and writing (no need to stop it, and no risk of copying a half-written WAL). The
copy is converted to a single self-contained file (no ``-wal``), checked with ``PRAGMA
integrity_check``, compressed, and only then renamed into place, so a backup file that
exists is complete. The newest ``keep`` backups are kept.

**Verified, not assumed.** ``create`` restores every new backup into a scratch file and
opens it the way the server does (:class:`~pokerlab.storage.ProgressStore`), then
compares row counts with the live database at the time of the copy. ``verify`` does the
same for any backup file. A backup that fails is deleted and reported.

**Restoring** replaces the database with a backup. Stop the server first (it holds the
database open). The current file, and its ``-wal``/``-shm`` companions, are moved aside
(``<name>.before-restore-<time>``), never deleted, so a restore can itself be undone.

Commands::

    python -m pokerlab.backup create  [--db PATH] [--dir DIR] [--keep N]
    python -m pokerlab.backup verify  FILE
    python -m pokerlab.backup restore FILE [--db PATH]
    python -m pokerlab.backup loop    [--db PATH] [--dir DIR] [--keep N] [--every SECONDS]
    python -m pokerlab.backup list    [--dir DIR]
    python -m pokerlab.backup fresh   [--dir DIR] [--max-age SECONDS]

``fresh`` succeeds only if the newest backup is at most ``--max-age`` seconds old (26 h by
default): the backup container's health check, so a backup job that keeps failing shows.

Defaults: ``--db`` is the server's database (``POKERLAB_DB`` or
``POKERLAB_DATA_DIR/pokerlab.sqlite3``), ``--dir`` is ``POKERLAB_BACKUP_DIR`` (or
``backups`` beside the database), ``--keep`` is 14.
"""

from __future__ import annotations

import argparse
import gzip
import logging
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

from .storage import ProgressStore, default_path

log = logging.getLogger("pokerlab.backup")

PREFIX = "pokerlab-"
SUFFIX = ".sqlite3.gz"
TABLES = (
    "profiles",
    "answers",
    "decisions",
    "hands",
    "decision_log",
    "kuhn_hands",
    "kuhn_strategies",
)
DEFAULT_KEEP = 14
RETRY = 300.0  # seconds before trying again after a failed or impossible backup
MAX_AGE = 26 * 3600.0


class BackupError(RuntimeError):
    pass


def default_dir(db_path: str | None = None) -> Path:
    if os.getenv("POKERLAB_BACKUP_DIR"):
        return Path(os.environ["POKERLAB_BACKUP_DIR"])
    return Path(db_path or default_path()).parent / "backups"


def _counts(db: sqlite3.Connection) -> dict[str, int]:
    have = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    return {t: db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABLES if t in have}


def _integrity(db: sqlite3.Connection) -> None:
    rows = [r[0] for r in db.execute("PRAGMA integrity_check")]
    if rows != ["ok"]:
        raise BackupError(f"integrity check failed: {rows[:3]}")


def _open_existing(path: str | Path) -> sqlite3.Connection:
    # mode=rw: never create an empty database where one was expected.
    return sqlite3.connect(f"file:{Path(path).resolve()}?mode=rw", uri=True)


def _fsync(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def create(
    db_path: str | None = None, dest: str | Path | None = None, keep: int = DEFAULT_KEEP
) -> dict:
    """Back up the database; returns ``{"file", "bytes", "counts"}``."""
    db_path = db_path or default_path()
    if not Path(db_path).is_file():
        raise BackupError(f"no database at {db_path}")
    dest = Path(dest) if dest else default_dir(db_path)
    dest.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    final = dest / f"{PREFIX}{stamp}{SUFFIX}"
    with tempfile.TemporaryDirectory(dir=dest, prefix=".backup-") as tmp:
        raw = Path(tmp) / "copy.sqlite3"
        src = _open_existing(db_path)
        try:
            copy = sqlite3.connect(raw)
            try:
                src.backup(copy)  # one consistent snapshot, while the server writes
                counts = _counts(copy)
                copy.execute("PRAGMA journal_mode=DELETE")  # one self-contained file
                _integrity(copy)
            finally:
                copy.close()
        finally:
            src.close()
        packed = Path(tmp) / final.name
        with open(raw, "rb") as fin, gzip.open(packed, "wb", compresslevel=6) as fout:
            shutil.copyfileobj(fin, fout)
        _fsync(packed)
        restored = verify(packed)
        if restored["counts"] != counts:
            raise BackupError(f"restored copy differs: {restored['counts']} != {counts}")
        os.replace(packed, final)
    prune(dest, keep)
    return {"file": str(final), "bytes": final.stat().st_size, "counts": counts}


def verify(backup: str | Path) -> dict:
    """Restore ``backup`` into a scratch file and open it as the server would.
    Returns ``{"file", "counts"}``; raises :class:`BackupError` if it is unusable."""
    backup = Path(backup)
    with tempfile.TemporaryDirectory(prefix="pokerlab-verify-") as tmp:
        target = Path(tmp) / "pokerlab.sqlite3"
        _unpack(backup, target)
        try:
            db = _open_existing(target)
            try:
                _integrity(db)
                counts = _counts(db)
            finally:
                db.close()
        except sqlite3.DatabaseError as exc:
            raise BackupError(f"{backup.name} is not a usable database: {exc}") from exc
        store = ProgressStore(str(target))  # what the server would do with it
        try:
            if not store.available:
                raise BackupError(f"the server could not open it: {store.error}")
        finally:
            store.close()
    return {"file": str(backup), "counts": counts}


def _unpack(backup: Path, target: Path) -> None:
    try:
        with gzip.open(backup, "rb") as fin, open(target, "wb") as fout:
            shutil.copyfileobj(fin, fout)
    except (OSError, EOFError) as exc:
        raise BackupError(f"cannot read {backup.name}: {exc}") from exc


def restore(backup: str | Path, db_path: str | None = None) -> dict:
    """Replace the database with ``backup`` (stop the server first). Returns
    ``{"restored", "counts", "previous"}``; ``previous`` lists the files moved aside."""
    backup = Path(backup)
    db = Path(db_path or default_path())
    info = verify(backup)
    db.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=db.parent, prefix=".restore-") as tmp:
        staged = Path(tmp) / db.name
        _unpack(backup, staged)
        _fsync(staged)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        moved = []
        for suffix in ("", "-wal", "-shm"):
            old = db.with_name(db.name + suffix)
            if old.exists():
                aside = old.with_name(f"{old.name}.before-restore-{stamp}")
                os.replace(old, aside)
                moved.append(str(aside))
        os.replace(staged, db)  # same directory: atomic
    return {"restored": str(db), "counts": info["counts"], "previous": moved}


def backups(dest: str | Path) -> list[Path]:
    """Backup files in ``dest``, oldest first (the names sort by time)."""
    d = Path(dest)
    return sorted(d.glob(f"{PREFIX}*{SUFFIX}")) if d.is_dir() else []


def prune(dest: str | Path, keep: int) -> list[Path]:
    old = backups(dest)[:-keep] if keep > 0 else []
    for p in old:
        p.unlink(missing_ok=True)
    return old


def age(dest: str | Path) -> float | None:
    """Seconds since the newest backup was written, or ``None`` if there is none."""
    files = backups(dest)
    return time.time() - files[-1].stat().st_mtime if files else None


def loop(db_path: str | None, dest: str | Path | None, keep: int, every: float) -> None:
    """Back up now and then every ``every`` seconds (the Compose backup service). After a
    failure, or while there is no database yet (a new server), try again after
    :data:`RETRY` seconds rather than leaving a whole period without a backup."""
    while True:
        wait = min(every, RETRY)
        try:
            if Path(db_path or default_path()).is_file():
                r = create(db_path, dest, keep)
                log.info("backup %s (%d bytes) %s", Path(r["file"]).name, r["bytes"], r["counts"])
                wait = every
            else:
                log.info("no database yet; nothing to back up")
        except Exception:  # keep running: the next attempt may succeed
            log.exception("backup failed")
        time.sleep(wait)


class AutoBackup:
    """Backups made by the server itself, for the Mac app, which has no backup service: one
    when it starts and then as time passes, whenever the newest is older than ``every``
    seconds. Runs in the background; a failure is logged and tried again later."""

    CHECK = 600.0

    def __init__(self, db_path: str, every: float, keep: int = DEFAULT_KEEP):
        self.db_path, self.every, self.keep = db_path, every, keep
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="auto-backup", daemon=True)

    @classmethod
    def from_env(cls) -> AutoBackup | None:
        """Per ``POKERLAB_AUTO_BACKUP_HOURS`` (unset or 0: off) and ``POKERLAB_BACKUP_KEEP``."""
        hours = float(os.getenv("POKERLAB_AUTO_BACKUP_HOURS", "").strip() or 0)
        keep = int(os.getenv("POKERLAB_BACKUP_KEEP", "").strip() or DEFAULT_KEEP)
        return cls(default_path(), hours * 3600, keep) if hours > 0 else None

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(8)  # let a backup being written finish

    def check(self) -> bool:
        """Back up if one is due; returns whether it did."""
        dest = default_dir(self.db_path)
        old = age(dest)
        if not Path(self.db_path).is_file() or (old is not None and old < self.every):
            return False
        r = create(self.db_path, dest, self.keep)
        log.info("backup %s (%d bytes)", Path(r["file"]).name, r["bytes"])
        return True

    def _run(self) -> None:
        while True:
            try:
                self.check()
            except Exception:  # never disturb the server
                log.exception("automatic backup failed")
            if self._stop.wait(self.CHECK):
                return


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser(
        prog="python -m pokerlab.backup", description=__doc__.split("\n")[0]
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("create", "loop", "list", "restore", "verify", "fresh"):
        p = sub.add_parser(name)
        if name in ("restore", "verify"):
            p.add_argument("file")
        if name != "verify":
            p.add_argument("--db", default=None)
        if name in ("create", "loop", "list", "fresh"):
            p.add_argument("--dir", default=None)
        if name in ("create", "loop"):
            p.add_argument("--keep", type=int, default=DEFAULT_KEEP)
        if name == "loop":
            p.add_argument("--every", type=float, default=24 * 3600)
        if name == "fresh":
            p.add_argument("--max-age", type=float, default=MAX_AGE)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "create":
            r = create(a.db, a.dir, a.keep)
            print(f"{r['file']}  {r['bytes']} bytes  {r['counts']}")
        elif a.cmd == "verify":
            r = verify(a.file)
            print(f"ok  {r['file']}  {r['counts']}")
        elif a.cmd == "restore":
            r = restore(a.file, a.db)
            print(f"restored {r['restored']}  {r['counts']}")
            for p in r["previous"]:
                print(f"  previous file kept as {p}")
        elif a.cmd == "list":
            for p in backups(a.dir or default_dir(a.db)):
                print(f"{p}  {p.stat().st_size} bytes")
        elif a.cmd == "fresh":
            old = age(a.dir or default_dir(a.db))
            if old is None or old > a.max_age:
                raise BackupError("no backup yet" if old is None else f"{old / 3600:.0f} h old")
            print(f"ok  newest backup is {old / 3600:.1f} h old")
        else:
            loop(a.db, a.dir, a.keep, a.every)
    except BackupError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
