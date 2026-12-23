"""Photos and documents wait in Cloud Tasks, so a crash or a big batch can't lose them.

The webhook puts each file message in the queue before it tells Meta "received". The
queue then calls /tasks/file a couple at a time and tries again if one fails. A task
holds what Meta sent about the file (sender, media id, caption, file name), never the
file itself, and Google deletes it once the file is dealt with.
"""

import hashlib
import hmac
from typing import Any, Final, Protocol

from app.whatsapp import IncomingMessage

SIGNATURE_HEADER: Final = "X-Task-Signature"
RETRY_HEADER: Final = "X-CloudTasks-TaskRetryCount"
MAX_TRIES: Final = 5
DEADLINE_SECONDS: Final = 300  # the Cloud Run request timeout


def sign_task(secret: str, body: bytes) -> str:
    return hmac.new(secret.encode(), b"task:" + body, hashlib.sha256).hexdigest()


def check_task(secret: str, body: bytes, signature: str | None) -> bool:
    return hmac.compare_digest(sign_task(secret, body), signature or "")


def is_last_try(retry_count: str | None) -> bool:
    """Cloud Tasks counts retries from 0 on the first try."""
    return bool(retry_count and retry_count.isdigit() and int(retry_count) >= MAX_TRIES - 1)


class FileQueue(Protocol):
    def add(self, message: IncomingMessage) -> None: ...


class CloudTasksQueue:
    def __init__(self, queue_path: str, url: str, secret: str, client: Any = None) -> None:
        if client is None:
            from google.cloud import tasks_v2

            client = tasks_v2.CloudTasksClient()
        self._client = client
        self._queue = queue_path
        self._url = url
        self._secret = secret

    def add(self, message: IncomingMessage) -> None:
        """Returns once Google has the task. Raises if it couldn't be saved."""
        from google.api_core.exceptions import AlreadyExists
        from google.cloud import tasks_v2
        from google.protobuf.duration_pb2 import Duration

        body = message.model_dump_json().encode()
        # Named after the message, so Meta sending it twice still makes one task.
        name = hashlib.sha256(message.id.encode()).hexdigest()
        task = tasks_v2.Task(
            name=f"{self._queue}/tasks/{name}",
            dispatch_deadline=Duration(seconds=DEADLINE_SECONDS),
            http_request=tasks_v2.HttpRequest(
                http_method=tasks_v2.HttpMethod.POST,
                url=self._url,
                headers={
                    "Content-Type": "application/json",
                    SIGNATURE_HEADER: sign_task(self._secret, body),
                },
                body=body,
            ),
        )
        try:
            self._client.create_task(parent=self._queue, task=task, timeout=10)
        except AlreadyExists:
            return
