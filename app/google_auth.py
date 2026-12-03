"""Linking the family's Google Drive: OAuth with the drive.file scope only.

The admin opens /connect once. Google sends them back to /oauth/callback with a
code, which we exchange for a refresh token. Nothing else about their Google
account is requested.
"""

import hashlib
import hmac
import secrets
import time
from typing import Any, Final

SCOPES: Final = ["https://www.googleapis.com/auth/drive.file"]
TOKEN_URI: Final = "https://oauth2.googleapis.com/token"  # noqa: S105 - a URL, not a secret
STATE_MAX_AGE_SECONDS: Final = 600


def make_state(key: str, now: float | None = None) -> str:
    """A signed, expiring OAuth state value, so the callback needs no server session."""
    issued = str(int(now if now is not None else time.time()))
    nonce = secrets.token_urlsafe(12)
    payload = f"{issued}.{nonce}"
    signature = hmac.new(key.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return f"{payload}.{signature}"


def check_state(key: str, state: str, now: float | None = None) -> bool:
    try:
        issued, nonce, signature = state.split(".")
        issued_at = int(issued)
    except ValueError:
        return False
    expected = hmac.new(key.encode(), f"{issued}.{nonce}".encode(), hashlib.sha256).hexdigest()
    age = (now if now is not None else time.time()) - issued_at
    return hmac.compare_digest(expected, signature) and 0 <= age <= STATE_MAX_AGE_SECONDS


class GoogleOAuth:
    def __init__(self, client_id: str, client_secret: str, redirect_uri: str) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self._redirect_uri = redirect_uri

    def _flow(self) -> Any:
        from google_auth_oauthlib.flow import Flow

        config = {
            "web": {
                "client_id": self._client_id,
                "client_secret": self._client_secret,
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": TOKEN_URI,
                "redirect_uris": [self._redirect_uri],
            }
        }
        return Flow.from_client_config(
            config,
            scopes=SCOPES,
            redirect_uri=self._redirect_uri,
            # The callback may land on another instance, so no PKCE verifier to keep.
            autogenerate_code_verifier=False,
        )

    def authorization_url(self, state: str) -> str:
        url, _ = self._flow().authorization_url(
            access_type="offline", prompt="consent", state=state
        )
        return str(url)

    def exchange_code(self, code: str) -> str:
        """Swap the callback code for a refresh token."""
        flow = self._flow()
        flow.fetch_token(code=code)
        refresh_token = flow.credentials.refresh_token
        if not refresh_token:
            raise RuntimeError("Google returned no refresh token")
        return str(refresh_token)

    def services(self, refresh_token: str) -> tuple[Any, Any]:
        """Drive v3 and Sheets v4 clients acting for the family."""
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build

        credentials = Credentials(  # type: ignore[no-untyped-call]
            token=None,
            refresh_token=refresh_token,
            client_id=self._client_id,
            client_secret=self._client_secret,
            token_uri=TOKEN_URI,
            scopes=SCOPES,
        )
        drive = build("drive", "v3", credentials=credentials, cache_discovery=False)
        sheets = build("sheets", "v4", credentials=credentials, cache_discovery=False)
        return drive, sheets
