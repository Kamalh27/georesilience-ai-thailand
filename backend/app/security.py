"""Officer key: a shared secret (MODERATION_KEY) for every write except the public report form.
A stop-gap until officers have real accounts; leave it unset only on a private machine."""

from __future__ import annotations

import hmac

from .config import settings


def officer_ok(key: str | None) -> bool:
    return settings.moderation_key is None or hmac.compare_digest(
        (key or "").encode(), settings.moderation_key.encode())
