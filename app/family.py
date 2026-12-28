"""The family's side of things: their vault in Drive and who belongs to the family."""

import threading
import time
from collections import deque
from collections.abc import Iterable
from typing import Any, Final, Protocol

from app import drive, sheet
from app.drive import VaultFile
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
    def append_rows(self, tab: str, rows: list[list[str]]) -> str | None: ...
    def read_rows(self, tab: str) -> list[list[str]]: ...
    def set_cells(self, a1_range: str, value: str) -> None: ...
    def read_file(self, file_id: str, max_bytes: int) -> tuple[bytes, str, str]: ...
    def tab_link(self, tab: str) -> str: ...
    def vault_files(self) -> list[VaultFile]: ...
    def trash_file(self, file_id: str) -> None: ...
    def mark_dates_read(self, file_id: str) -> None: ...
    def delete_rows(self, tab: str, rows: list[int]) -> None: ...


class GoogleFamily:
    """Family backed by Google Drive and the Family Index Sheet."""

    def __init__(self, oauth: GoogleOAuth, store: StateStore) -> None:
        self._oauth = oauth
        self._store = store
        self._members: dict[str, Member] | None = None
        self._members_loaded_at = 0.0
        self._person_folders: dict[str, str] = {}
        self._headers_checked = False
        self._tab_ids: dict[str, int] = {}
        # Files are handled side by side: look up or create shared things one at a time.
        self._lock = threading.RLock()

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
        self._tab_ids.clear()
        self._headers_checked = False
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
        with self._lock:
            folder_id = self._person_folders.get(person)
            if folder_id is None:
                folder_id = drive.find_or_create_folder(drive_api, person, state.folder_id)
                self._person_folders[person] = folder_id
        return drive.upload_file(drive_api, folder_id, name, mime, data)

    def _sheets(self) -> tuple[Any, str]:
        state = self._state()
        _, sheets_api = self._oauth.services(state.refresh_token)
        with self._lock:
            if not self._headers_checked:
                # Sheets made before a column was added get the new header once.
                sheet.write_headers(sheets_api, state.sheet_id, "Documents")
                # Sheets made before a tab was added get the tab once.
                self._tab_ids["Facts"] = sheet.ensure_tab(sheets_api, state.sheet_id, "Facts")
                dates_id = sheet.ensure_tab(sheets_api, state.sheet_id, "Dates")
                self._tab_ids["Dates"] = dates_id
                sheet.write_dropdown(sheets_api, state.sheet_id, "Dates", "Kind", dates_id)
                self._headers_checked = True
        return sheets_api, state.sheet_id

    def append_rows(self, tab: str, rows: list[list[str]]) -> str | None:
        sheets_api, sheet_id = self._sheets()
        return sheet.append_rows(sheets_api, sheet_id, tab, rows)

    def read_rows(self, tab: str) -> list[list[str]]:
        sheets_api, sheet_id = self._sheets()
        return sheet.read_rows(sheets_api, sheet_id, tab)

    def set_cells(self, a1_range: str, value: str) -> None:
        sheets_api, sheet_id = self._sheets()
        sheet.set_cells(sheets_api, sheet_id, a1_range, value)

    def _tab_id(self, sheets_api: Any, sheet_id: str, tab: str) -> int:
        if tab not in self._tab_ids:
            self._tab_ids[tab] = sheet.ensure_tab(sheets_api, sheet_id, tab)
        return self._tab_ids[tab]

    def tab_link(self, tab: str) -> str:
        sheets_api, sheet_id = self._sheets()
        return sheet.tab_url(sheet_id, self._tab_id(sheets_api, sheet_id, tab))

    def delete_rows(self, tab: str, rows: list[int]) -> None:
        sheets_api, sheet_id = self._sheets()
        sheet.delete_rows(sheets_api, sheet_id, self._tab_id(sheets_api, sheet_id, tab), rows)

    def vault_files(self) -> list[VaultFile]:
        drive_api, _ = self._oauth.services(self._state().refresh_token)
        return drive.list_files(drive_api)

    def trash_file(self, file_id: str) -> None:
        drive_api, _ = self._oauth.services(self._state().refresh_token)
        drive.trash_file(drive_api, file_id)

    def mark_dates_read(self, file_id: str) -> None:
        drive_api, _ = self._oauth.services(self._state().refresh_token)
        drive.mark_dates_read(drive_api, file_id)

    def read_file(self, file_id: str, max_bytes: int) -> tuple[bytes, str, str]:
        state = self._state()
        drive_api, _ = self._oauth.services(state.refresh_token)
        return drive.download_file(drive_api, file_id, max_bytes)

    def members(self, refresh: bool = False) -> dict[str, Member] | None:
        """Members from the Sheet, cached for a few minutes. None until Drive is linked."""
        state = self._store.load()
        if state is None:
            return None
        with self._lock:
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


WELCOMED: Final = "welcomed"


def _key(name: str) -> str:
    return " ".join(name.lower().split())


class Welcomed:
    """Who has had the welcome message, so each member gets it once on first contact.

    The Log tab is the record (one "welcomed" row per member), so a restart or a new
    Cloud Run instance doesn't welcome anyone twice. It is read once per instance.
    """

    def __init__(self, names: Iterable[str] | None = None) -> None:
        self._names: set[str] | None = None if names is None else {_key(name) for name in names}
        self._lock = threading.Lock()

    def claim(self, family: "Family", name: str) -> bool:
        """True the first time for this member, after which it is False."""
        key = _key(name)
        with self._lock:
            if self._names is None:
                self._names = {
                    _key(row[1])
                    for row in family.read_rows("Log")
                    if len(row) > 2 and row[2] == WELCOMED
                }
            if key in self._names:
                return False
            self._names.add(key)
            return True
