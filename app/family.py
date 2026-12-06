"""The family's side of things: their vault in Drive and who belongs to the family."""

import time
from collections import deque
from typing import Protocol

from app import drive, sheet
from app.google_auth import GoogleOAuth
from app.sheet import Member
from app.state import StateStore, VaultState

MEMBERS_CACHE_SECONDS = 300


class VaultNotConnected(Exception):
    """Drive hasn't been linked yet (or the link was lost)."""


class Family(Protocol):
    def connect_url(self, state: str) -> str: ...
    def finish_connect(self, code: str) -> VaultState: ...
    def members(self, refresh: bool = False) -> dict[str, Member] | None: ...
    def store_file(self, person: str, name: str, mime: str, data: bytes) -> tuple[str, str]: ...
    def append_rows(self, tab: str, rows: list[list[str]]) -> None: ...


class GoogleFamily:
    """Family backed by Google Drive and the Family Index Sheet."""

    def __init__(self, oauth: GoogleOAuth, store: StateStore) -> None:
        self._oauth = oauth
        self._store = store
        self._members: dict[str, Member] | None = None
        self._members_loaded_at = 0.0
        self._person_folders: dict[str, str] = {}

    def connect_url(self, state: str) -> str:
        return self._oauth.authorization_url(state)

    def finish_connect(self, code: str) -> VaultState:
        refresh_token = self._oauth.exchange_code(code)
        existing = self._store.load()
        if existing:
            # Reconnecting: keep the same folder and sheet, just refresh the token.
            state = existing.model_copy(update={"refresh_token": refresh_token})
        else:
            drive_api, sheets_api = self._oauth.services(refresh_token)
            folder_id = drive.create_vault(drive_api)
            sheet_id = sheet.create_index_sheet(sheets_api, drive_api, folder_id)
            state = VaultState(refresh_token=refresh_token, folder_id=folder_id, sheet_id=sheet_id)
        self._store.save(state)
        self._members = None
        self._person_folders.clear()
        return state

    def _state(self) -> VaultState:
        state = self._store.load()
        if state is None:
            raise VaultNotConnected
        return state

    def store_file(self, person: str, name: str, mime: str, data: bytes) -> tuple[str, str]:
        """Upload into the person's subfolder of the Vault. Returns (file id, link)."""
        state = self._state()
        drive_api, _ = self._oauth.services(state.refresh_token)
        folder_id = self._person_folders.get(person)
        if folder_id is None:
            folder_id = drive.find_or_create_folder(drive_api, person, state.folder_id)
            self._person_folders[person] = folder_id
        return drive.upload_file(drive_api, folder_id, name, mime, data)

    def append_rows(self, tab: str, rows: list[list[str]]) -> None:
        state = self._state()
        _, sheets_api = self._oauth.services(state.refresh_token)
        sheet.append_rows(sheets_api, state.sheet_id, tab, rows)

    def members(self, refresh: bool = False) -> dict[str, Member] | None:
        """Members from the Sheet, cached for a few minutes. None until Drive is linked."""
        state = self._store.load()
        if state is None:
            return None
        fresh = time.monotonic() - self._members_loaded_at < MEMBERS_CACHE_SECONDS
        if self._members is None or not fresh or refresh:
            _, sheets_api = self._oauth.services(state.refresh_token)
            self._members = sheet.read_members(sheets_api, state.sheet_id)
            self._members_loaded_at = time.monotonic()
        return self._members


class SeenMessages:
    """Remembers recent WhatsApp message ids so Meta's retries are handled once."""

    def __init__(self, size: int = 2000) -> None:
        self._order: deque[str] = deque(maxlen=size)
        self._ids: set[str] = set()

    def first_time(self, message_id: str) -> bool:
        if message_id in self._ids:
            return False
        if len(self._order) == self._order.maxlen:
            self._ids.discard(self._order[0])
        self._order.append(message_id)
        self._ids.add(message_id)
        return True
