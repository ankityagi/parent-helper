import hashlib
import hmac
import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import Services, create_app
from app.sheet import Member
from app.state import VaultState

APP_SECRET = "test-app-secret"
ADMIN_KEY = "test-admin-key"


class FakeMessenger:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []

    def send_text(self, to: str, body: str) -> None:
        self.sent.append((to, body))


class FakeFamily:
    def __init__(self, members: dict[str, Member] | None) -> None:
        self._members = members
        self.codes: list[str] = []

    def connect_url(self, state: str) -> str:
        return f"https://accounts.example/auth?state={state}"

    def finish_connect(self, code: str) -> VaultState:
        self.codes.append(code)
        return VaultState(refresh_token="rt", folder_id="folder123", sheet_id="sheet123")

    def members(self) -> dict[str, Member] | None:
        return self._members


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
