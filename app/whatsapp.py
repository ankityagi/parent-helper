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
    mime_type: str | None = None
    filename: str | None = None  # documents only
    caption: str | None = None
    button_id: str | None = None  # a tapped reply button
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
                        mime_type=media.get("mime_type") if isinstance(media, dict) else None,
                        filename=media.get("filename") if isinstance(media, dict) else None,
                        caption=media.get("caption") if isinstance(media, dict) else None,
                        button_id=_button_id(msg),
                        group_id=msg.get("group_id"),
                    )
                )
    return messages


_MEDIA_TYPES = {"image", "document", "audio", "video", "sticker"}


def _button_id(msg: dict[str, Any]) -> str | None:
    """Reply buttons arrive as interactive.button_reply; template buttons as button.payload."""
    interactive = msg.get("interactive") or {}
    reply = interactive.get("button_reply") or {}
    if reply.get("id"):
        return str(reply["id"])
    button = msg.get("button") or {}
    return str(button["payload"]) if button.get("payload") else None


class SendError(Exception):
    """Meta refused a request. Carries only the status and Meta's numeric error code."""

    def __init__(self, http_status: int, error_code: int | None) -> None:
        super().__init__(f"WhatsApp send failed: HTTP {http_status}, Meta code {error_code}")
        self.http_status = http_status
        self.error_code = error_code


class MediaTooLarge(Exception):
    """The file is over our size cap; nothing was downloaded."""


class Media(BaseModel):
    """A downloaded file, held in memory for one request only."""

    data: bytes
    mime_type: str


class Messenger(Protocol):
    def send_text(self, to: str, body: str) -> None: ...
    def download_media(self, media_id: str, max_bytes: int) -> Media: ...
    def send_buttons(self, to: str, body: str, buttons: list[tuple[str, str]]) -> None: ...
    def send_document(self, to: str, data: bytes, mime: str, filename: str) -> None: ...
    def send_template(self, to: str, name: str, language: str, params: list[str]) -> None: ...


class WhatsAppClient:
    """Minimal Cloud API client. Messages are sent and forgotten; nothing is stored."""

    def __init__(
        self,
        access_token: str,
        phone_number_id: str,
        api_version: str,
        http: httpx.Client | None = None,
    ) -> None:
        self._graph = f"https://graph.facebook.com/{api_version}"
        self._url = f"{self._graph}/{phone_number_id}/messages"
        self._http = http or httpx.Client(timeout=15)
        self._headers = {"Authorization": f"Bearer {access_token}"}

    def send_text(self, to: str, body: str) -> None:
        self._send(to, {"type": "text", "text": {"preview_url": False, "body": body}})

    def send_buttons(self, to: str, body: str, buttons: list[tuple[str, str]]) -> None:
        """Up to 3 reply buttons as (id, title). Titles are cut to WhatsApp's 20 characters."""
        self._send(
            to,
            {
                "type": "interactive",
                "interactive": {
                    "type": "button",
                    "body": {"text": body[:1024]},
                    "action": {
                        "buttons": [
                            {"type": "reply", "reply": {"id": bid[:256], "title": title[:20]}}
                            for bid, title in buttons[:3]
                        ]
                    },
                },
            },
        )

    def send_document(self, to: str, data: bytes, mime: str, filename: str) -> None:
        """Upload the file to WhatsApp from memory and send it. Images go as photos."""
        try:
            uploaded = self._http.post(
                f"{self._url.removesuffix('/messages')}/media",
                headers=self._headers,
                data={"messaging_product": "whatsapp", "type": mime},
                files={"file": (filename, data, mime)},
            )
        except httpx.TransportError as error:
            raise SendError(0, None) from error
        if uploaded.is_error:
            raise SendError(uploaded.status_code, _meta_error_code(uploaded))
        media_id = uploaded.json()["id"]
        if mime.startswith("image/"):
            self._send(to, {"type": "image", "image": {"id": media_id}})
        else:
            self._send(to, {"type": "document", "document": {"id": media_id, "filename": filename}})

    def send_template(self, to: str, name: str, language: str, params: list[str]) -> None:
        """An approved template: the only way to start a chat outside the 24-hour window."""
        self._send(
            to,
            {
                "type": "template",
                "template": {
                    "name": name,
                    "language": {"code": language},
                    "components": [
                        {
                            "type": "body",
                            "parameters": [{"type": "text", "text": p[:200]} for p in params],
                        }
                    ],
                },
            },
        )

    def _send(self, to: str, message: dict[str, Any]) -> None:
        try:
            response = self._http.post(
                self._url,
                headers=self._headers,
                json={
                    "messaging_product": "whatsapp",
                    "recipient_type": "individual",
                    "to": to,
                    **message,
                },
            )
        except httpx.TransportError as error:
            raise SendError(0, None) from error
        if response.is_error:
            raise SendError(response.status_code, _meta_error_code(response))

    def download_media(self, media_id: str, max_bytes: int) -> Media:
        """Fetch a file the user sent. Bytes stay in memory; nothing touches disk."""
        try:
            meta = self._http.get(f"{self._graph}/{media_id}", headers=self._headers)
            if meta.is_error:
                raise SendError(meta.status_code, _meta_error_code(meta))
            info = meta.json()
            if int(info.get("file_size") or 0) > max_bytes:
                raise MediaTooLarge
            with self._http.stream("GET", info["url"], headers=self._headers) as response:
                if response.is_error:
                    raise SendError(response.status_code, None)
                chunks: list[bytes] = []
                size = 0
                for chunk in response.iter_bytes():
                    size += len(chunk)
                    if size > max_bytes:
                        raise MediaTooLarge
                    chunks.append(chunk)
        except httpx.TransportError as error:
            raise SendError(0, None) from error
        return Media(data=b"".join(chunks), mime_type=str(info.get("mime_type", "")))


def _meta_error_code(response: httpx.Response) -> int | None:
    """Meta's error code, e.g. 190 (token expired) or 131030 (number not a test recipient)."""
    try:
        code = response.json().get("error", {}).get("code")
    except ValueError:
        return None
    return code if isinstance(code, int) else None
