"""Sign-in for the family dashboard: a one-time link from the bot, then a signed cookie.

There is no user table and no password. A family member sends "dashboard" to the bot,
which replies with a link that works once, for 15 minutes. Opening it sets a cookie
that is good for 7 days. Both are HMAC-signed values that carry the member's WhatsApp
number, and every request checks that the number is still in the Members tab, so
removing someone from the Sheet signs them out.
"""

import base64
import hashlib
import hmac
import json
import secrets
import time
from collections import deque
from typing import Final

LINK_SECONDS: Final = 15 * 60
SESSION_SECONDS: Final = 7 * 24 * 60 * 60
COOKIE: Final = "fv_session"

# What a member can send to get a link. Compared after lower-casing and trimming.
REQUEST_WORDS: Final = frozenset(
    {"dashboard", "website", "web", "site", "link", "dashboard link", "dashboard bhejo"}
)


def is_dashboard_request(text: str | None) -> bool:
    cleaned = " ".join((text or "").lower().strip(" .!?/").split())
    return cleaned in REQUEST_WORDS


def signing_key(dashboard_secret: str, admin_key: str) -> bytes | None:
    """Its own secret if set, else one derived from the admin key. None turns sign-in off."""
    if dashboard_secret:
        return dashboard_secret.encode()
    if admin_key:
        return hmac.new(admin_key.encode(), b"dashboard-v1", hashlib.sha256).digest()
    return None


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


class Signer:
    def __init__(self, key: bytes) -> None:
        self._key = key

    def _mac(self, body: str) -> str:
        return _b64(hmac.new(self._key, body.encode(), hashlib.sha256).digest())

    def make(self, kind: str, number: str, lifetime: int, now: float | None = None) -> str:
        payload = {
            "k": kind,
            "n": number,
            "e": int((now if now is not None else time.time()) + lifetime),
            "j": secrets.token_urlsafe(12),
        }
        body = _b64(json.dumps(payload, separators=(",", ":")).encode())
        return f"{body}.{self._mac(body)}"

    def read(self, token: str, kind: str, now: float | None = None) -> tuple[str, str] | None:
        """(number, nonce) for a token of this kind that is signed by us and not expired."""
        body, _, mac = token.partition(".")
        if not body or not mac or not hmac.compare_digest(mac, self._mac(body)):
            return None
        try:
            payload = json.loads(_unb64(body))
        except ValueError:
            return None
        if not isinstance(payload, dict) or payload.get("k") != kind:
            return None
        expires = payload.get("e")
        if not isinstance(expires, int) or expires < (now if now is not None else time.time()):
            return None
        number, nonce = payload.get("n"), payload.get("j")
        if not isinstance(number, str) or not isinstance(nonce, str):
            return None
        return number, nonce


class UsedLinks:
    """Nonces of sign-in links already used, so each link works once.

    Kept in memory: enough for one Cloud Run instance. If the service ever scales out,
    a link could work once per instance until it expires 15 minutes later.
    """

    def __init__(self, size: int = 5000) -> None:
        self._order: deque[str] = deque(maxlen=size)
        self._ids: set[str] = set()

    def use(self, nonce: str) -> bool:
        """True the first time a nonce is used."""
        if nonce in self._ids:
            return False
        if len(self._order) == self._order.maxlen:
            self._ids.discard(self._order[0])
        self._order.append(nonce)
        self._ids.add(nonce)
        return True

    def seen(self, nonce: str) -> bool:
        return nonce in self._ids
