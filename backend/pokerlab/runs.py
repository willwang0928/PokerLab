"""Checkpoints of long computations: Simulation Lab experiments and Kuhn training runs.

They live in ``runs.sqlite3`` beside the progress database, never in it: everything here can
be computed again, and losing it loses no gameplay. A run has one row, and its work so far
is either numbered *parts* (a finished Lab session each) or one *state* (a training solver).

* **No duplicates.** A part's key is the run and its number; writing it again changes nothing.
* **No corruption.** Rows are written in transactions and carry a SHA-256 over their content
  and identity. A damaged part is dropped and computed again; a run whose own row is damaged
  is dropped; a damaged file is set aside and a new one started.
* **No mixing of versions.** A run is continued only by the same code (:func:`fingerprint`).
* **Bounded.** :data:`KEEP` runs per owner and kind, :data:`MAX_RUNS` and :data:`MAX_BYTES`
  over everything, and nothing older than :data:`MAX_AGE_DAYS`; running work is never dropped.

Failing storage never fails a run: it goes on without checkpoints, and the log says so.
"""

from __future__ import annotations

import contextlib
import functools
import hashlib
import json
import logging
import os
import sqlite3
import sys
import threading
import time
import zlib
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .storage import default_path

log = logging.getLogger(__name__)

FORMAT = 1
KEEP = 10
MAX_RUNS = 100
MAX_BYTES = 64 * 1024 * 1024
MAX_AGE_DAYS = 30

_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs(
  id TEXT PRIMARY KEY, kind TEXT NOT NULL, owner TEXT NOT NULL, created REAL NOT NULL,
  meta BLOB NOT NULL, state BLOB, sum TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS parts(
  run TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE, part INTEGER NOT NULL,
  units INTEGER NOT NULL, data BLOB NOT NULL, sum TEXT NOT NULL, PRIMARY KEY(run, part));
"""


@functools.cache
def fingerprint() -> str:
    """Identifies the code whose results can be combined: every module except the web layer,
    Expert's strategy, and the Python version (float summation differs between some)."""
    root = Path(__file__).parent
    h = hashlib.sha256(repr(sys.version_info[:2]).encode())
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if p.suffix in (".py", ".zip") and rel.parts[0] not in ("api", "__pycache__"):
            h.update(f"{rel.as_posix()}:{p.stat().st_size}:".encode() + p.read_bytes())
    return h.hexdigest()[:24]


def _pack(value: Any) -> bytes:
    return zlib.compress(json.dumps(value, separators=(",", ":")).encode())


def _sum(*parts: Any) -> str:
    h = hashlib.sha256()
    for p in parts:
        raw = p if isinstance(p, bytes) else repr(p).encode()
        h.update(f"{len(raw)}:".encode() + raw)
    return h.hexdigest()


@dataclass
class SavedRun:
    id: str
    owner: str
    created: float
    meta: dict[str, Any]
    state: Any
    units: int  # total over its parts

    @property
    def current(self) -> bool:
        """Whether this code may continue it."""
        return self.meta.get("code") == fingerprint()


def _guarded(default: Any):
    """Storage trouble is logged, and answered with ``default``."""

    def wrap(fn):
        @functools.wraps(fn)
        def inner(self, *args, **kw):
            try:
                with self._lock:
                    return fn(self, *args, **kw) if self._db is not None else default
            except (sqlite3.Error, OSError) as exc:
                log.warning("Run checkpoints: %s failed: %s", fn.__name__, exc)
                return default

        return inner

    return wrap


class RunStore:
    def __init__(self, path: str):
        self.path = path
        self._lock = threading.RLock()
        self._db: sqlite3.Connection | None = None
        for attempt in (1, 2):
            try:
                self._open()
                return
            except sqlite3.DatabaseError as exc:
                self.close()
                if isinstance(exc, sqlite3.OperationalError) or attempt == 2:
                    log.warning("Run checkpoints are unavailable: %s", exc)
                    return
                log.warning("%s is damaged (%s); starting a new one", path, exc)
                for end in ("-wal", "-shm"):
                    with contextlib.suppress(OSError):
                        os.remove(path + end)
                os.replace(path, path + ".damaged")  # one is kept
            except OSError as exc:
                log.warning("Run checkpoints are unavailable: %s", exc)
                return

    @classmethod
    def beside_progress(cls) -> RunStore | None:
        """The store next to the progress database; none when that is only in memory."""
        path = default_path()
        return None if path == ":memory:" else cls(str(Path(path).with_name("runs.sqlite3")))

    def _open(self) -> None:
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=5, isolation_level=None, check_same_thread=False)
        self._db = db
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version not in (0, FORMAT):
            raise sqlite3.DatabaseError(f"unknown format {version}")
        db.execute("PRAGMA auto_vacuum=FULL")  # deleted runs give their space back
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=NORMAL")
        db.execute("PRAGMA foreign_keys=ON")
        if db.execute("PRAGMA quick_check(1)").fetchone()[0] != "ok":
            raise sqlite3.DatabaseError("failed its check")
        db.executescript(_SCHEMA)
        db.execute(f"PRAGMA user_version={FORMAT}")
        with contextlib.suppress(OSError):
            os.chmod(self.path, 0o600)

    @property
    def available(self) -> bool:
        return self._db is not None

    @staticmethod
    def key(*what: Any) -> str:
        """An id for a run named by what it computes and the code that computes it."""
        return _sum(fingerprint(), json.dumps(what, sort_keys=True))[:32]

    def close(self) -> None:
        with self._lock:
            if self._db is not None:
                with contextlib.suppress(sqlite3.Error):
                    self._db.close()
                self._db = None

    # ------------------------------------------------------------------ writing

    @_guarded(False)
    def save(
        self, kind: str, run: str, owner: str, created: float, meta: dict[str, Any], state=None
    ) -> bool:
        """Create the run or replace its row (its parts stay). ``meta`` gets the code's
        fingerprint unless it has one."""
        m = _pack({"code": fingerprint(), **meta})
        s = None if state is None else _pack(state)
        self._db.execute(
            "INSERT INTO runs VALUES(?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET"
            " meta=excluded.meta, state=excluded.state, sum=excluded.sum",
            (run, kind, owner, created, m, s, _sum(run, kind, owner, created, m, s)),
        )
        return True

    @_guarded(False)
    def update(
        self, kind: str, run: str, owner: str, created: float, meta: dict[str, Any], state=None
    ) -> bool:
        """:meth:`save`, but only while the run exists: a late write must not bring back a
        run that was discarded."""
        if self._db.execute("SELECT 1 FROM runs WHERE id=?", (run,)).fetchone() is None:
            return False
        return self.save(kind, run, owner, created, meta, state)

    @_guarded(False)
    def add_part(self, run: str, part: int, units: int, value: Any) -> bool:
        """Add a finished part, once, to a run that exists."""
        data = _pack(value)
        return (
            self._db.execute(
                "INSERT OR IGNORE INTO parts SELECT ?,?,?,?,? WHERE EXISTS"
                "(SELECT 1 FROM runs WHERE id=?)",
                (run, part, units, data, _sum(run, part, units, data), run),
            ).rowcount
            == 1
        )

    @_guarded(None)
    def delete(self, run: str) -> None:
        self._db.execute("DELETE FROM runs WHERE id=?", (run,))

    @_guarded(())
    def prune(self, kind: str, active: Collection[str] = ()) -> Collection[str]:
        """Enforce the limits, oldest runs first, sparing ``active`` ones. Returns the ids
        of this kind that were dropped."""
        size = {
            r: n
            for r, n in self._db.execute(
                "SELECT id, length(meta) + coalesce(length(state), 0) + coalesce("
                "(SELECT sum(length(data)) FROM parts WHERE run = id), 0) FROM runs"
            )
        }
        rows = self._db.execute(
            "SELECT id, kind, owner, created FROM runs ORDER BY created DESC, id"
        ).fetchall()
        oldest = time.time() - MAX_AGE_DAYS * 86400
        per: dict[tuple, int] = {}
        kept = total = 0
        dropped = []
        for run, k, owner, created in rows:
            mine = per[k, owner] = per.get((k, owner), 0) + 1
            fits = mine <= KEEP and kept < MAX_RUNS and total + size[run] <= MAX_BYTES
            # Runs of the other kind may be active without our knowing: only age and
            # their own manager's prune remove those.
            if run in active or k != kind or (fits and created >= oldest):
                kept += 1
                total += size[run]
            else:
                self.delete(run)
                dropped.append(run)
        return dropped

    # ------------------------------------------------------------------ reading

    @_guarded(())
    def load(self, kind: str) -> list[SavedRun]:
        """Every run of a kind, oldest first, without its parts."""
        out = []
        rows = self._db.execute(
            "SELECT id, owner, created, meta, state, sum,"
            " (SELECT coalesce(sum(units), 0) FROM parts WHERE run = id)"
            " FROM runs WHERE kind=? ORDER BY created, id",
            (kind,),
        ).fetchall()
        for run, owner, created, meta, state, check, units in rows:
            try:
                if _sum(run, kind, owner, created, meta, state) != check:
                    raise ValueError("checksum")
                m = json.loads(zlib.decompress(meta))
                s = None if state is None else json.loads(zlib.decompress(state))
            except (ValueError, TypeError, zlib.error) as exc:
                log.warning("Checkpoint of run %s is damaged (%s) and was dropped", run, exc)
                self.delete(run)
                continue
            out.append(SavedRun(run, owner, created, m, s, units))
        return out

    @_guarded({})
    def parts(self, run: str) -> dict[int, Any]:
        """The run's intact parts by number. Damaged ones are removed, so that they can be
        computed and saved again."""
        out = {}
        for part, units, data, check in self._db.execute(
            "SELECT part, units, data, sum FROM parts WHERE run=? ORDER BY part", (run,)
        ).fetchall():
            try:
                if _sum(run, part, units, data) != check:
                    raise ValueError("checksum")
                out[part] = json.loads(zlib.decompress(data))
            except (ValueError, TypeError, zlib.error) as exc:
                log.warning("Part %s of run %s is damaged (%s); it will be redone", part, run, exc)
                self.drop_part(run, part)
        return out

    @_guarded(None)
    def drop_part(self, run: str, part: int) -> None:
        self._db.execute("DELETE FROM parts WHERE run=? AND part=?", (run, part))
