"""Photos and documents go through the file queue, so a burst or a crash can't lose them."""

from typing import Any

from fastapi.testclient import TestClient
from google.api_core.exceptions import AlreadyExists

from app.google_auth import GoogleOAuth
from app.main import Services, create_app
from app.queue import MAX_TRIES, RETRY_HEADER, SIGNATURE_HEADER, CloudTasksQueue, sign_task
from app.whatsapp import IncomingMessage, Media
from tests.conftest import (
    APP_SECRET,
    PAPA,
    FakeExtractor,
    FakeFamily,
    FakeMessenger,
    already_welcomed,
    document_payload,
    make_settings,
    signed,
    text_payload,
)
from tests.test_intake import LIC


class FakeQueue:
    def __init__(self, broken: bool = False) -> None:
        self.messages: list[IncomingMessage] = []
        self.broken = broken

    def add(self, message: IncomingMessage) -> None:
        if self.broken:
            raise RuntimeError("queue is down")
        self.messages.append(message)


class FlakyFamily(FakeFamily):
    failures = 0

    def store_file(self, person: str, name: str, mime: str, data: bytes) -> tuple[str, str]:
        if self.failures:
            self.failures -= 1
            raise RuntimeError("Drive is down")
        return super().store_file(person, name, mime, data)


def setup(broken: bool = False) -> tuple[TestClient, FakeQueue, FlakyFamily, FakeMessenger]:
    family = FlakyFamily({PAPA.number: PAPA})
    messenger = FakeMessenger()
    queue = FakeQueue(broken)
    services = Services(
        settings=make_settings(),
        messenger=messenger,
        family=family,
        extractor=FakeExtractor(LIC),
        welcomed=already_welcomed(family),
        file_queue=queue,
    )
    return TestClient(create_app(services)), queue, family, messenger


def send(client: TestClient, payload: dict[str, Any]) -> int:
    body, headers = signed(payload)
    return client.post("/webhook", content=body, headers=headers).status_code


def run_task(client: TestClient, message: IncomingMessage, retry: int = 0) -> int:
    body = message.model_dump_json().encode()
    headers = {SIGNATURE_HEADER: sign_task(APP_SECRET, body), RETRY_HEADER: str(retry)}
    return client.post("/tasks/file", content=body, headers=headers).status_code


def test_a_burst_of_photos_is_queued_then_all_filed() -> None:
    client, queue, family, messenger = setup()
    for n in range(56):
        assert send(client, document_payload(PAPA.number, f"wamid.{n}", "image")) == 200
    assert len(queue.messages) == 56
    assert messenger.downloads == []  # nothing is read until the queue asks
    for n, message in enumerate(queue.messages):
        messenger.media = Media(data=f"photo {n}".encode(), mime_type="image/jpeg")
        assert run_task(client, message) == 200
    assert len(family.stored) == 56
    assert len(family.rows["Documents"]) == 56


def test_meta_is_asked_to_resend_when_the_queue_is_down() -> None:
    client, _, family, _ = setup(broken=True)
    assert send(client, document_payload(PAPA.number)) == 503
    assert family.stored == []


def test_texts_skip_the_queue() -> None:
    client, queue, _, messenger = setup()
    assert send(client, text_payload(PAPA.number, "hello")) == 200
    assert queue.messages == []
    assert len(messenger.sent) == 1


def test_a_failed_file_is_retried_without_bothering_the_sender() -> None:
    client, queue, family, messenger = setup()
    family.failures = 1
    send(client, document_payload(PAPA.number))
    assert run_task(client, queue.messages[0]) == 500
    assert messenger.sent == []
    assert run_task(client, queue.messages[0], retry=1) == 200
    assert len(family.stored) == 1


def test_the_sender_is_told_when_the_last_try_fails() -> None:
    client, queue, family, messenger = setup()
    family.failures = 1
    send(client, document_payload(PAPA.number))
    assert run_task(client, queue.messages[0], retry=MAX_TRIES - 1) == 200
    assert len(messenger.sent) == 1


def test_a_file_already_in_the_log_is_not_filed_again() -> None:
    client, queue, family, _ = setup()
    send(client, document_payload(PAPA.number))
    assert run_task(client, queue.messages[0]) == 200
    assert run_task(client, queue.messages[0], retry=1) == 200
    assert len(family.stored) == 1


def test_unsigned_tasks_are_refused() -> None:
    client, _, family, _ = setup()
    body = IncomingMessage(id="x", sender=PAPA.number, type="image", media_id="m")
    response = client.post("/tasks/file", content=body.model_dump_json())
    assert response.status_code == 403
    # A signature Meta made for a webhook doesn't work here either.
    raw, headers = signed(document_payload(PAPA.number))
    headers[SIGNATURE_HEADER] = headers["x-hub-signature-256"].removeprefix("sha256=")
    assert client.post("/tasks/file", content=raw, headers=headers).status_code == 403
    assert family.stored == []


class FakeTasksClient:
    def __init__(self) -> None:
        self.tasks: dict[str, Any] = {}

    def create_task(self, parent: str, task: Any, timeout: float) -> None:
        if task.name in self.tasks:
            raise AlreadyExists("same name")
        self.tasks[task.name] = task


def test_the_same_message_makes_one_signed_task() -> None:
    tasks = FakeTasksClient()
    queue = CloudTasksQueue(
        "projects/p/locations/l/queues/q", "https://x.test/tasks/file", APP_SECRET, tasks
    )
    message = IncomingMessage(id="wamid.a/b+c=", sender=PAPA.number, type="image", media_id="m")
    queue.add(message)
    queue.add(message)
    ((name, task),) = tasks.tasks.items()
    assert name.startswith("projects/p/locations/l/queues/q/tasks/")
    request = task.http_request
    assert request.url == "https://x.test/tasks/file"
    assert request.headers[SIGNATURE_HEADER] == sign_task(APP_SECRET, request.body)
    assert IncomingMessage.model_validate_json(request.body) == message


def test_google_clients_are_built_once_with_a_connection_per_request() -> None:
    oauth = GoogleOAuth("id", "secret", "https://x.test/cb")
    drive, sheets = oauth.services("token")
    assert oauth.services("token") == (drive, sheets)
    first, second = drive.files().list(), drive.files().list()
    assert first.http is not second.http
    assert oauth.services("new token")[0] is not drive
