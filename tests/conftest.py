import dataclasses
import datetime as dt
import hashlib
import hmac
import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.dedupe import checksum
from app.drive import VaultFile
from app.family import Welcomed
from app.llm import Extraction
from app.main import Services, create_app
from app.sheet import Member
from app.state import VaultState
from app.whatsapp import Media, MediaTooLarge

APP_SECRET = "test-app-secret"
ADMIN_KEY = "test-admin-key"


class FakeMessenger:
    def __init__(self, media: Media | None = None) -> None:
        self.sent: list[tuple[str, str]] = []
        self.media = media or Media(data=b"%PDF-1.7 fake", mime_type="application/pdf")
        self.downloads: list[str] = []
        self.buttons = []
        self.documents = []
        self.templates = []

    def send_text(self, to: str, body: str) -> None:
        self.sent.append((to, body))

    buttons: list[tuple[str, str, list[tuple[str, str]]]]
    documents: list[tuple[str, bytes, str, str]]

    def send_buttons(self, to: str, body: str, buttons: list[tuple[str, str]]) -> None:
        self.buttons.append((to, body, buttons))

    def send_document(self, to: str, data: bytes, mime: str, filename: str) -> None:
        self.documents.append((to, data, mime, filename))

    templates: list[tuple[str, str, str, list[str]]]

    def send_template(self, to: str, name: str, language: str, params: list[str]) -> None:
        self.templates.append((to, name, language, params))

    def download_media(self, media_id: str, max_bytes: int) -> Media:
        self.downloads.append(media_id)
        if len(self.media.data) > max_bytes:
            raise MediaTooLarge
        return self.media


class FakeFamily:
    def __init__(self, members: dict[str, Member] | None) -> None:
        self._members = members
        self.codes: list[str] = []
        self.stored = []
        self.refreshes = 0
        self.cell_writes: list[tuple[str, str]] = []
        self.reads: list[str] = []
        self.rows = {}
        self.files: list[VaultFile] = []

    def connect_url(self, state: str) -> str:
        return f"https://accounts.example/auth?state={state}"

    def finish_connect(self, code: str) -> VaultState:
        self.codes.append(code)
        return VaultState(refresh_token="rt", folder_id="folder123", sheet_id="sheet123")

    def members(self, refresh: bool = False) -> dict[str, Member] | None:
        self.refreshes += int(refresh)
        return self._members

    stored: list[tuple[str, str, str, bytes]]
    rows: dict[str, list[list[str]]]

    def store_file(self, person: str, name: str, mime: str, data: bytes) -> tuple[str, str]:
        self.stored.append((person, name, mime, data))
        file_id = f"file-{len(self.stored)}"
        link = f"https://drive.google.com/file/d/{file_id}/view"
        created = dt.datetime(2026, 12, 1, tzinfo=dt.UTC) + dt.timedelta(hours=len(self.stored))
        self.files.append(VaultFile(file_id, link, checksum(data), created, dates_read=True))
        return file_id, link

    def vault_files(self) -> list[VaultFile]:
        return list(self.files)

    def trash_file(self, file_id: str) -> None:
        self.files = [file for file in self.files if file.file_id != file_id]

    def mark_dates_read(self, file_id: str) -> None:
        self.files = [
            dataclasses.replace(file, dates_read=True) if file.file_id == file_id else file
            for file in self.files
        ]

    def delete_rows(self, tab: str, rows: list[int]) -> None:
        for number in sorted(rows, reverse=True):
            del self.rows[tab][number - 2]

    def append_rows(self, tab: str, rows: list[list[str]]) -> str | None:
        if not rows:
            return None
        existing = self.rows.setdefault(tab, [])
        first = len(existing) + 2  # row 1 is the header
        existing.extend(rows)
        return f"{tab}!A{first}:G{first + len(rows) - 1}"

    def read_rows(self, tab: str) -> list[list[str]]:
        width = {"Documents": 12, "Facts": 6}.get(tab, 7)
        return [[*row, *[""] * width][:width] for row in self.rows.get(tab, [])]

    def set_cells(self, a1_range: str, value: str) -> None:
        self.cell_writes.append((a1_range, value))

    def tab_link(self, tab: str) -> str:
        return f"https://sheet.example/{tab.lower()}"

    def read_file(self, file_id: str, max_bytes: int) -> tuple[bytes, str, str]:
        self.reads.append(file_id)
        return b"%PDF stored", "application/pdf", "2026-12-05 LIC.pdf"


class FakeExtractor:
    def __init__(self, result: Extraction) -> None:
        self.result = result
        self.calls: list[dict[str, Any]] = []

    def extract(
        self,
        data: bytes,
        mime: str,
        people: list[str],
        caption: str | None,
        filename: str | None,
        today: dt.date,
    ) -> Extraction:
        self.calls.append(
            {"mime": mime, "people": people, "caption": caption, "filename": filename}
        )
        return self.result


def make_settings() -> Settings:
    return Settings(
        whatsapp_verify_token="verify-me",
        whatsapp_app_secret=APP_SECRET,
        whatsapp_access_token="wa-token",
        whatsapp_phone_number_id="12345",
        google_client_id="client-id",
        google_client_secret="client-secret",
        public_base_url="https://example.test",
        admin_connect_key=ADMIN_KEY,
        state_backend="memory",
    )


PAPA = Member(name="Ramesh Tyagi", number="919800000001", role="parent", language="hinglish")


@pytest.fixture
def messenger() -> FakeMessenger:
    return FakeMessenger()


@pytest.fixture
def family() -> FakeFamily:
    return FakeFamily({PAPA.number: PAPA})


@pytest.fixture
def services(messenger: FakeMessenger, family: FakeFamily) -> Services:
    return Services(settings=make_settings(), messenger=messenger, family=family)


@pytest.fixture
def client(services: Services) -> TestClient:
    return TestClient(create_app(services))


def signed(payload: dict[str, Any]) -> tuple[bytes, dict[str, str]]:
    body = json.dumps(payload).encode()
    digest = hmac.new(APP_SECRET.encode(), body, hashlib.sha256).hexdigest()
    return body, {"x-hub-signature-256": f"sha256={digest}", "content-type": "application/json"}


def text_payload(sender: str, text: str, message_id: str = "wamid.1") -> dict[str, Any]:
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "messages": [
                                {
                                    "from": sender,
                                    "id": message_id,
                                    "timestamp": "1764700000",
                                    "type": "text",
                                    "text": {"body": text},
                                }
                            ],
                        },
                    }
                ]
            }
        ],
    }


def document_payload(
    sender: str,
    message_id: str = "wamid.doc",
    msg_type: str = "document",
    caption: str | None = "Papa ki LIC",
) -> dict[str, Any]:
    payload = text_payload(sender, "", message_id)
    msg = payload["entry"][0]["changes"][0]["value"]["messages"][0]
    msg.pop("text")
    msg["type"] = msg_type
    media: dict[str, Any] = {"id": "media-7", "mime_type": "application/pdf"}
    if msg_type == "document":
        media["filename"] = "scan_0042.pdf"
    if caption:
        media["caption"] = caption
    msg[msg_type] = media
    return payload


def already_welcomed(family: FakeFamily) -> Welcomed:
    """Everyone on the list has had the welcome, so a test sees only the reply it's about."""
    return Welcomed(member.name for member in (family.members() or {}).values())
