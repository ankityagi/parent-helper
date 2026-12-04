"""Milestone 1: with only the WhatsApp values set, the bot echoes 1:1 messages."""

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import Services, create_app
from app.whatsapp import SendError, WhatsAppClient
from tests.conftest import FakeFamily, FakeMessenger, signed, text_payload

TEST_RECIPIENT = "15550002222"


def whatsapp_only_settings() -> Settings:
    """Just the four values from Meta's API Setup page, nothing from Google."""
    return Settings(
        whatsapp_verify_token="verify-me",
        whatsapp_app_secret="test-app-secret",
        whatsapp_access_token="wa-token",
        whatsapp_phone_number_id="12345",
        echo_mode=True,
        state_backend="memory",
        _env_file=None,  # type: ignore[call-arg]
    )


@pytest.fixture
def echo_client(messenger: FakeMessenger) -> TestClient:
    services = Services(
        settings=whatsapp_only_settings(), messenger=messenger, family=FakeFamily(None)
    )
    return TestClient(create_app(services))


def test_text_is_echoed_without_google(echo_client: TestClient, messenger: FakeMessenger) -> None:
    body, headers = signed(text_payload(TEST_RECIPIENT, "hello bot"))
    assert echo_client.post("/webhook", content=body, headers=headers).status_code == 200
    assert messenger.sent == [(TEST_RECIPIENT, "Echo: hello bot")]


def test_media_is_acknowledged_not_kept(echo_client: TestClient, messenger: FakeMessenger) -> None:
    payload = text_payload(TEST_RECIPIENT, "")
    msg = payload["entry"][0]["changes"][0]["value"]["messages"][0]
    msg["type"] = "image"
    msg.pop("text")
    msg["image"] = {"id": "media-1"}
    body, headers = signed(payload)
    echo_client.post("/webhook", content=body, headers=headers)
    assert messenger.sent == [(TEST_RECIPIENT, "Echo: got your image. (Echo mode keeps nothing.)")]


def test_echo_still_handles_retries_once(echo_client: TestClient, messenger: FakeMessenger) -> None:
    body, headers = signed(text_payload(TEST_RECIPIENT, "hi", "wamid.dup"))
    echo_client.post("/webhook", content=body, headers=headers)
    echo_client.post("/webhook", content=body, headers=headers)
    assert len(messenger.sent) == 1


def test_connect_is_off_until_google_is_set_up(echo_client: TestClient) -> None:
    assert echo_client.get("/connect", params={"key": ""}).status_code == 503
    assert echo_client.get("/oauth/callback", params={"code": "c", "state": "s"}).status_code == 503


class FailingMessenger:
    def send_text(self, to: str, body: str) -> None:
        raise SendError(400, 131030)


def test_send_failure_is_logged_with_meta_code(capsys: pytest.CaptureFixture[str]) -> None:
    services = Services(
        settings=whatsapp_only_settings(), messenger=FailingMessenger(), family=FakeFamily(None)
    )
    client = TestClient(create_app(services))
    body, headers = signed(text_payload(TEST_RECIPIENT, "secret words"))
    assert client.post("/webhook", content=body, headers=headers).status_code == 200
    out = capsys.readouterr().out
    assert '"event": "send_failed"' in out
    assert '"error_code": 131030' in out
    assert "secret words" not in out


def test_client_reads_meta_error_code() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"code": 190, "message": "token expired"}})

    client = WhatsAppClient(
        "token", "555", "v23.0", http=httpx.Client(transport=httpx.MockTransport(handler))
    )
    with pytest.raises(SendError) as caught:
        client.send_text(TEST_RECIPIENT, "hi")
    assert caught.value.error_code == 190
    assert caught.value.http_status == 401


def test_network_failure_becomes_send_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    client = WhatsAppClient(
        "token", "555", "v23.0", http=httpx.Client(transport=httpx.MockTransport(handler))
    )
    with pytest.raises(SendError) as caught:
        client.send_text(TEST_RECIPIENT, "hi")
    assert caught.value.http_status == 0
