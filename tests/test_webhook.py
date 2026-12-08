from fastapi.testclient import TestClient

from app.main import Services
from tests.conftest import PAPA, FakeFamily, FakeMessenger, signed, text_payload


def test_health_answers_on_both_paths(client: TestClient) -> None:
    assert client.get("/health").text == "ok"
    assert client.get("/healthz").text == "ok"


def test_meta_verification_handshake(client: TestClient) -> None:
    params = {"hub.mode": "subscribe", "hub.verify_token": "verify-me", "hub.challenge": "42"}
    response = client.get("/webhook", params=params)
    assert response.status_code == 200
    assert response.text == "42"


def test_handshake_with_wrong_token_is_refused(client: TestClient) -> None:
    params = {"hub.mode": "subscribe", "hub.verify_token": "nope", "hub.challenge": "42"}
    assert client.get("/webhook", params=params).status_code == 403


def test_unsigned_webhook_is_rejected(client: TestClient, messenger: FakeMessenger) -> None:
    body, headers = signed(text_payload(PAPA.number, "hi"))
    headers["x-hub-signature-256"] = "sha256=" + "0" * 64
    response = client.post("/webhook", content=body, headers=headers)
    assert response.status_code == 401
    assert messenger.sent == []


def test_family_member_gets_a_welcome_in_their_language(
    client: TestClient, messenger: FakeMessenger
) -> None:
    body, headers = signed(text_payload(PAPA.number, "hello"))
    assert client.post("/webhook", content=body, headers=headers).status_code == 200
    assert len(messenger.sent) == 1
    to, text = messenger.sent[0]
    assert to == PAPA.number
    assert text.startswith("Namaste Ramesh")


def test_stranger_gets_one_polite_line_only(client: TestClient, messenger: FakeMessenger) -> None:
    for message_id in ("wamid.a", "wamid.b"):
        body, headers = signed(text_payload("15550001111", "hi", message_id))
        client.post("/webhook", content=body, headers=headers)
    assert len(messenger.sent) == 1
    assert "private family assistant" in messenger.sent[0][1]


def test_meta_retries_are_handled_once(client: TestClient, messenger: FakeMessenger) -> None:
    body, headers = signed(text_payload(PAPA.number, "hello", "wamid.same"))
    client.post("/webhook", content=body, headers=headers)
    client.post("/webhook", content=body, headers=headers)
    assert len(messenger.sent) == 1


def test_status_updates_send_nothing(client: TestClient, messenger: FakeMessenger) -> None:
    payload = {"entry": [{"changes": [{"value": {"statuses": [{"id": "wamid.x"}]}}]}]}
    body, headers = signed(payload)
    assert client.post("/webhook", content=body, headers=headers).status_code == 200
    assert messenger.sent == []


def test_nothing_is_sent_before_drive_is_connected(
    services: Services, messenger: FakeMessenger
) -> None:
    from app.main import create_app

    services.family = FakeFamily(members=None)
    client = TestClient(create_app(services))
    body, headers = signed(text_payload(PAPA.number, "hello"))
    assert client.post("/webhook", content=body, headers=headers).status_code == 200
    assert messenger.sent == []


def test_group_messages_are_ignored_in_the_alpha(
    client: TestClient, messenger: FakeMessenger
) -> None:
    payload = text_payload(PAPA.number, "hello")
    payload["entry"][0]["changes"][0]["value"]["messages"][0]["group_id"] = "group-1"
    body, headers = signed(payload)
    client.post("/webhook", content=body, headers=headers)
    assert messenger.sent == []


def test_unknown_sender_rereads_the_members_tab_once(
    client: TestClient, family: FakeFamily
) -> None:
    body, headers = signed(text_payload("15550001111", "hi", "wamid.new"))
    client.post("/webhook", content=body, headers=headers)
    assert family.refreshes == 1
