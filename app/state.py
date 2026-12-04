"""Where the alpha keeps its one piece of state: the family's vault settings.

This is the Google refresh token plus the ids of the Vault folder and the Index
Sheet. It lives in Secret Manager in production; there is no database.
"""

import json
from typing import Protocol

from pydantic import BaseModel


class VaultState(BaseModel):
    refresh_token: str
    folder_id: str
    sheet_id: str


class StateStore(Protocol):
    def load(self) -> VaultState | None: ...
    def save(self, state: VaultState) -> None: ...


class MemoryStateStore:
    def __init__(self, state: VaultState | None = None) -> None:
        self._state = state

    def load(self) -> VaultState | None:
        return self._state

    def save(self, state: VaultState) -> None:
        self._state = state


class FileStateStore:
    """Local development only: keeps the state in a gitignored JSON file."""

    def __init__(self, path: str) -> None:
        from pathlib import Path

        self._path = Path(path)

    def load(self) -> VaultState | None:
        if not self._path.exists():
            return None
        return VaultState.model_validate_json(self._path.read_text())

    def save(self, state: VaultState) -> None:
        self._path.write_text(state.model_dump_json())
        self._path.chmod(0o600)


class SecretManagerStateStore:
    """Stores the state as the latest version of one Secret Manager secret."""

    def __init__(self, project: str, secret_id: str) -> None:
        from google.cloud import secretmanager

        self._client = secretmanager.SecretManagerServiceClient()
        self._secret = f"projects/{project}/secrets/{secret_id}"
        self._cached: VaultState | None = None

    def load(self) -> VaultState | None:
        if self._cached is not None:
            return self._cached
        from google.api_core import exceptions

        try:
            response = self._client.access_secret_version(name=f"{self._secret}/versions/latest")
        except exceptions.NotFound:
            return None
        self._cached = VaultState.model_validate(json.loads(response.payload.data))
        return self._cached

    def save(self, state: VaultState) -> None:
        from google.cloud import secretmanager

        self._client.add_secret_version(
            parent=self._secret,
            payload=secretmanager.SecretPayload(data=state.model_dump_json().encode()),
        )
        self._cached = state
