"""Per-IP request limits for a public server (off by default; ``POKERLAB_RATE_LIMIT=1``).

**Algorithm.** A fixed window per (bucket, client IP): at most ``limit`` requests in
each ``window`` seconds, then 429 with ``Retry-After`` until the window ends. A fixed
window can let through up to twice the limit around a window boundary; for keeping one
client from monopolising the server that is good enough, and it needs one counter per
client rather than a log of timestamps.

**Bounded memory.** Counters live in one ordered dict, least recently updated first.
Each call drops expired counters from the front, and when more than ``max_clients``
counters exist the oldest are dropped even if unexpired, so memory never exceeds
``max_clients`` entries. Under a flood of distinct addresses this forgets old counters
early (letting those clients through again) rather than growing without bound.

**Which address.** Only ``request.client.host``, the address uvicorn reports for the
connection, with IPv6 addresses grouped by /64 (:func:`client_id`): one household or
server normally holds a whole /64, so counting single addresses would limit nobody.
This module never reads ``X-Forwarded-For`` or similar headers, which any client can
set. Behind a reverse proxy, uvicorn replaces the peer address with the forwarded one
only when the connection comes from an address in ``--forwarded-allow-ips`` (default
``127.0.0.1``, a proxy on the same machine); see ``docs/deployment.md``.

**Scope.** One process's memory: correct for the single-process deployment PokerLab
requires, and reset by a restart.
"""

from __future__ import annotations

import ipaddress
import math
import os
import threading
import time
from collections import OrderedDict
from collections.abc import Callable

from fastapi import HTTPException, Request

# bucket -> (requests, window seconds), per client IP. Generous for a person playing
# (about one action per second, auto-deal, Lab polling at 1 Hz); tight for scripts.
DEFAULT_RULES: dict[str, tuple[int, float]] = {
    "session_create": (20, 60),
    "play": (300, 60),  # deal and act
    "review": (60, 60),  # post-hand review and hand record (0.5-1 s of CPU each)
    "training": (60, 60),
    "equity": (30, 60),
    "lab_submit": (6, 60),
    "lab_read": (300, 60),  # status polling, list, estimate, CSV
    "kuhn_compute": (30, 60),  # training runs, comparisons and matches
    "profile_create": (10, 3600),
    "profile": (300, 60),
}
MAX_CLIENTS = 20_000


def enabled_by_env() -> bool:
    return os.getenv("POKERLAB_RATE_LIMIT", "").strip().lower() in ("1", "true", "yes", "on")


def client_id(host: str) -> str:
    """The key an address is counted under: IPv4 as it is, IPv6 by its /64 network."""
    try:
        ip = ipaddress.ip_address(host.partition("%")[0])
    except ValueError:
        return host
    if ip.version == 4:
        return str(ip)
    if ip.ipv4_mapped is not None:
        return str(ip.ipv4_mapped)
    return str(ipaddress.ip_network((ip, 64), strict=False))


class RateLimiter:
    def __init__(
        self,
        rules: dict[str, tuple[int, float]] | None = None,
        max_clients: int = MAX_CLIENTS,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.rules = dict(DEFAULT_RULES if rules is None else rules)
        self.max_clients = max_clients
        self._clock = clock
        self._lock = threading.Lock()
        # (bucket, ip) -> (window end, count), least recently updated first
        self._counts: OrderedDict[tuple[str, str], tuple[float, int]] = OrderedDict()

    def hit(self, bucket: str, client: str) -> float | None:
        """Count one request. Returns ``None`` if allowed, else seconds until allowed."""
        limit, window = self.rules[bucket]
        now = self._clock()
        key = (bucket, client)
        with self._lock:
            self._expire(now)
            end, count = self._counts.pop(key, (now + window, 0))
            if end <= now:
                end, count = now + window, 0
            if count >= limit:
                self._counts[key] = (end, count)
                return end - now
            self._counts[key] = (end, count + 1)
            while len(self._counts) > self.max_clients:
                self._counts.popitem(last=False)
            return None

    def __len__(self) -> int:
        with self._lock:
            return len(self._counts)

    def _expire(self, now: float) -> None:
        # Front entries are the least recently updated; stop at the first live one (a
        # live one may hide expired ones behind it, which the size cap still bounds).
        while self._counts:
            key, (end, _) = next(iter(self._counts.items()))
            if end > now:
                break
            del self._counts[key]

    def dependency(self, bucket: str) -> Callable[[Request], None]:
        """A FastAPI dependency that limits the route under ``bucket``."""
        if bucket not in self.rules:
            raise KeyError(bucket)

        def check(request: Request) -> None:
            client = client_id(request.client.host) if request.client else "unknown"
            wait = self.hit(bucket, client)
            if wait is not None:
                seconds = max(1, math.ceil(wait))
                raise HTTPException(
                    status_code=429,
                    detail=f"Too many requests; please wait {seconds} s and try again",
                    headers={"Retry-After": str(seconds)},
                )

        return check
