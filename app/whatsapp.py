"""WhatsApp Cloud API: webhook signature check, payload parsing, and sending."""

import hashlib
import hmac
from typing import Any, Protocol

import httpx
from pydantic import BaseModel


def verify_signature(app_secret: str, body: bytes, header: str | None) -> bool:
    """Check Meta's X-Hub-Signature-256 header against the raw request body."""
    if not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header.removeprefix("sha256="))


class IncomingMessage(BaseModel):
    """The parts of an inbound message the bot needs. Text stays in memory only."""

    id: str
    sender: str  # WhatsApp id: country code + number, digits only
    type: str  # text, image, document, audio, ...
    text: str | None = None
    media_id: str | None = None
    group_id: str | None = None  # set when the message came from a group (Phase 2)


def parse_messages(payload: dict[str, Any]) -> list[IncomingMessage]:
    """Pull user messages out of a webhook payload; status updates are ignored."""
    messages: list[IncomingMessage] = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            for msg in value.get("messages", []):
                msg_type = msg.get("type", "unknown")
                media = msg.get(msg_type) if msg_type in _MEDIA_TYPES else None
                messages.append(
                    IncomingMessage(
                        id=msg["id"],
                        sender=msg["from"],
                        type=msg_type,
                        text=(msg.get("text") or {}).get("body"),
                        media_id=media.get("id") if isinstance(media, dict) else None,
                        group_id=msg.get("group_id"),
                    )
                )
    return messages


_MEDIA_TYPES = {"image", "document", "audio", "video", "sticker"}


class SendError(Exception):
    """Meta refused a send. Carries only the status and Meta's numeric error code."""

    def __init__(self, http_status: int, error_code: int | None) -> None:
        super().__init__(f"WhatsApp send failed: HTTP {http_status}, Meta code {error_code}")
        self.http_status = http_status
        self.error_code = error_code


class Messenger(Protocol):
    def send_text(self, to: str, body: str) -> None: ...


class WhatsAppClient:
    """Minimal Cloud API client. Messages are sent and forgotten; nothing is stored."""

    def __init__(
        self,
        access_token: str,
        phone_number_id: str,
        api_version: str,
        http: httpx.Client | None = None,
    ) -> None:
        self._url = f"https://graph.facebook.com/{api_version}/{phone_number_id}/messages"
        self._http = http or httpx.Client(timeout=15)
        self._headers = {"Authorization": f"Bearer {access_token}"}

    def send_text(self, to: str, body: str) -> None:
        try:
            response = self._post(to, body)
        except httpx.TransportError as error:
            raise SendError(0, None) from error
        if response.is_error:
            raise SendError(response.status_code, _meta_error_code(response))

    def _post(self, to: str, body: str) -> httpx.Response:
        return self._http.post(
            self._url,
            headers=self._headers,
            json={
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": to,
                "type": "text",
                "text": {"preview_url": False, "body": body},
            },
        )


def _meta_error_code(response: httpx.Response) -> int | None:
    """Meta's error code, e.g. 190 (token expired) or 131030 (number not a test recipient)."""
    try:
        code = response.json().get("error", {}).get("code")
    except ValueError:
        return None
    return code if isinstance(code, int) else None
