"""The Skin's door: a write gate for the HTTP services (Observatory and SharedWorld).

Reading the world stays open. Changing it (spawn, act, approve, step...) needs the
write token once a service listens beyond this machine. With no token on a public
bind, the service refuses to start (fail closed, principle P1) unless the operator
explicitly opts into an open door for a trusted lab network.

The token comes from ``--write-token`` or the ``BIGBANG_WRITE_TOKEN`` environment
variable. It is compared in constant time and never logged.
"""

from __future__ import annotations

import hmac
import os
from typing import Mapping

TOKEN_ENV = "BIGBANG_WRITE_TOKEN"
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})


class GateError(ValueError):
    """A service was asked to open its write door unsafely."""


def is_loopback(host: str) -> bool:
    h = (host or "").strip().lower()
    return h in LOOPBACK_HOSTS or h.startswith("127.")


def resolve_write_token(host: str, token: str | None = None, *, allow_open: bool = False) -> str | None:
    """Return the token that guards writes, or ``None`` for an open door.

    An open door is allowed only on loopback, or when ``allow_open`` is set on purpose.
    """
    chosen = (token if token is not None else os.environ.get(TOKEN_ENV, "")).strip() or None
    if chosen is None and not is_loopback(host) and not allow_open:
        raise GateError(
            f"refusing to accept writes on {host!r} without a write token: "
            f"set {TOKEN_ENV} (or --write-token), bind to 127.0.0.1, or pass --insecure-open-door"
        )
    return chosen


def authorized(headers: Mapping[str, str] | None, token: str | None) -> bool:
    """True when the request may write. ``Authorization: Bearer <token>`` or ``X-Bigbang-Token``."""
    if token is None:
        return True
    if headers is None:
        return False
    supplied = ""
    auth = headers.get("Authorization") or ""
    if auth.startswith("Bearer "):
        supplied = auth[len("Bearer "):].strip()
    if not supplied:
        supplied = (headers.get("X-Bigbang-Token") or "").strip()
    if not supplied:
        return False
    return hmac.compare_digest(supplied.encode("utf-8"), token.encode("utf-8"))


def client_headers(token: str | None = None) -> dict[str, str]:
    """Headers a client sends so its writes pass the gate (empty when no token is known)."""
    chosen = (token if token is not None else os.environ.get(TOKEN_ENV, "")).strip()
    return {"Authorization": f"Bearer {chosen}"} if chosen else {}


__all__ = ["GateError", "TOKEN_ENV", "authorized", "client_headers", "is_loopback", "resolve_write_token"]
