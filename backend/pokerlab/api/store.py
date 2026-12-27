"""In-memory game store: bounded, thread-safe, and partitioned by owner.

Every game belongs to the owner that created it (see :mod:`pokerlab.api.owner`); a
lookup by anyone else finds nothing. Limits:

* **Per owner:** at most ``per_owner`` games. Creating one more replaces that owner's
  least recently used game (an abandoned tab), never anyone else's.
* **Globally:** at most ``max_sessions`` games. When full, a finished game or one idle
  for ``evict_idle`` seconds is dropped to make room; if every game is live and
  recent, the new game is refused (:class:`StoreFull`, HTTP 503) rather than ending
  someone's game.
* Games idle for ``idle_ttl`` seconds expire.

Games live in this process's memory only: the server must run as **one process** (one
uvicorn worker), or a player's requests could reach a process that does not hold their
game. A restart ends every game; the client can then continue the match in a new one from
its last finished hand (``resume`` in the create request).
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict

from ..session import HeadsUpSession, SessionStatus


class StoreFull(RuntimeError):
    """Every slot holds a live, recently used game."""


class SessionStore:
    def __init__(
        self,
        max_sessions: int = 500,
        idle_ttl: float = 2 * 3600,
        per_owner: int = 5,
        evict_idle: float = 30 * 60,
    ):
        # session id -> (owner, session), least recently used first
        self._sessions: OrderedDict[str, tuple[str, HeadsUpSession]] = OrderedDict()
        self._lock = threading.Lock()
        self.max_sessions = max_sessions
        self.idle_ttl = idle_ttl
        self.per_owner = per_owner
        self.evict_idle = evict_idle

    def add(self, session: HeadsUpSession, owner: str) -> None:
        """Store a new game for ``owner``. Raises :class:`StoreFull` if there is no room
        without ending another owner's live game."""
        with self._lock:
            now = time.monotonic()
            for sid in [s for s, (_, v) in self._sessions.items() if self._expired(v, now)]:
                del self._sessions[sid]
            mine = [s for s, (o, _) in self._sessions.items() if o == owner]
            while len(mine) >= self.per_owner:
                del self._sessions[mine.pop(0)]  # this owner's least recently used
            if len(self._sessions) >= self.max_sessions:
                victim = next(
                    (s for s, (_, v) in self._sessions.items() if self._evictable(v, now)),
                    None,
                )
                if victim is None:
                    raise StoreFull("The server is full; please try again in a few minutes")
                del self._sessions[victim]
            self._sessions[session.id] = (owner, session)

    def get(self, session_id: str, owner: str) -> HeadsUpSession | None:
        """The owner's game, or ``None`` (unknown, expired, or someone else's)."""
        with self._lock:
            entry = self._sessions.get(session_id)
            if entry is None or entry[0] != owner:
                return None
            session = entry[1]
            now = time.monotonic()
            if self._expired(session, now):
                del self._sessions[session_id]
                return None
            session.last_active = now
            self._sessions.move_to_end(session_id)
            return session

    def remove(self, session_id: str, owner: str) -> bool:
        with self._lock:
            entry = self._sessions.get(session_id)
            if entry is None or entry[0] != owner:
                return False
            del self._sessions[session_id]
            return True

    def count(self, owner: str) -> int:
        with self._lock:
            return sum(1 for o, _ in self._sessions.values() if o == owner)

    def __len__(self) -> int:
        with self._lock:
            return len(self._sessions)

    def _expired(self, session: HeadsUpSession, now: float) -> bool:
        return now - session.last_active > self.idle_ttl

    def _evictable(self, session: HeadsUpSession, now: float) -> bool:
        if session.status == SessionStatus.GAME_OVER:
            return True
        return now - session.last_active > self.evict_idle
