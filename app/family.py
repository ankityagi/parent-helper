"""The family's side of things: their vault in Drive and who belongs to the family."""

import time
from collections import deque
from typing import Protocol

from app import drive, sheet
from app.google_auth import GoogleOAuth
from app.sheet import Member
from app.state import StateStore, VaultState

MEMBERS_CACHE_SECONDS = 300


class Family(Protocol):
    def connect_url(self, state: str) -> str: ...
    def finish_connect(self, code: str) -> VaultState: ...
    def members(self) -> dict[str, Member] | None: ...


class GoogleFamily:
    """Family backed by Google Drive and the Family Index Sheet."""

    def __init__(self, oauth: GoogleOAuth, store: StateStore) -> None:
        self._oauth = oauth
        self._store = store
        self._members: dict[str, Member] | None = None
        self._members_loaded_at = 0.0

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
        return state

    def members(self) -> dict[str, Member] | None:
        """Members from the Sheet, cached for a few minutes. None until Drive is linked."""
        state = self._store.load()
        if state is None:
            return None
        fresh = time.monotonic() - self._members_loaded_at < MEMBERS_CACHE_SECONDS
        if self._members is None or not fresh:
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
