"""Anonymous ownership of games and Lab experiments.

There are no accounts. Each browser generates a random **client key** once (256 bits,
kept in its local storage) and sends it with every request as the ``X-PokerLab-Client``
header. The server never stores the key: a resource belongs to ``owner = SHA-256(key)``,
and a request for a game or an experiment whose owner differs gets 404, exactly as if it
did not exist, so probing cannot reveal that someone else's resource is there.

The key is a credential: it travels only in a header (never in a URL, so it is not in
access logs or browser history), it is validated here by hand rather than by a request
model (validation errors echo their input, and that must never include the key), and
it is never logged. Error messages say only that the key is missing or malformed.

Anyone can make up new keys, so ownership gives isolation and per-owner fairness, not
abuse protection: the per-IP rate limits (:mod:`pokerlab.api.ratelimit`) do that.
"""

from __future__ import annotations

import hashlib
import re

from fastapi import HTTPException, Request

HEADER = "X-PokerLab-Client"
# 32-128 URL-safe characters: base64url or hex of at least 192 bits.
_KEY = re.compile(r"^[A-Za-z0-9_-]{32,128}$")


def owner_of(key: str | None) -> str | None:
    """The owner id for a client key, or ``None`` if the key is missing or malformed."""
    if key is None or not _KEY.fullmatch(key):
        return None
    return hashlib.sha256(key.encode()).hexdigest()


def require_owner(request: Request) -> str:
    """FastAPI dependency: the requesting client's owner id (400 without a valid key)."""
    owner = owner_of(request.headers.get(HEADER))
    if owner is None:
        raise HTTPException(
            status_code=400,
            detail=f"A valid client key is required (the {HEADER} header); reload the page",
        )
    return owner
