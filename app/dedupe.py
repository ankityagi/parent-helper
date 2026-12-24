"""Keep one copy of each paper.

Two files are the same only when their bytes match (SHA-256). Titles aren't enough: the
model can name the same photo two ways, and two different papers can share a title.
Drive already keeps every file's checksum, so there is nothing extra for us to store.
"""

import datetime as dt
import hashlib
import threading
from dataclasses import dataclass
from typing import Final

from app.drive import VaultFile
from app.family import Family
from app.log import log_event
from app.sheet import TABS

BOT: Final = "Bot"  # who the Log tab names for the daily clean-up
REMOVED: Final = "removed copy"
# A file this new may still be waiting for its Documents row.
SETTLE: Final = dt.timedelta(minutes=30)

_DOC: Final = TABS["Documents"]
_PERSON, _TITLE, _FILE_ID = (_DOC.index(name) for name in ("Person", "Title", "File id"))
_IDS, _TOP5, _SUMMARY = (_DOC.index(name) for name in ("Masked ids", "Top 5", "Summary"))
_STATUS: Final = TABS["Dates"].index("Status")

# The same photo sent twice in one batch is handled side by side: make the second wait
# for the first. One of 64 locks per checksum, so different files rarely wait.
_LOCKS: Final = [threading.Lock() for _ in range(64)]


def checksum(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def filing_lock(sha256: str) -> threading.Lock:
    return _LOCKS[int(sha256[:8], 16) % len(_LOCKS)]


@dataclass(frozen=True)
class Copy:
    """A file already in the Vault. The title is empty when it has no Documents row."""

    file_id: str
    link: str
    title: str = ""
    person: str = ""


def find_copy(family: Family, sha256: str) -> Copy | None:
    files = [file for file in family.vault_files() if file.sha256 == sha256]
    if not files:
        return None
    rows = {row[_FILE_ID]: row for row in family.read_rows("Documents")}
    for file in files:
        row = rows.get(file.file_id)
        if row is not None:
            return Copy(file.file_id, file.link, row[_TITLE] or "Document", row[_PERSON])
    return Copy(files[0].file_id, files[0].link)


def _detail(row: list[str]) -> int:
    """How much a Documents row knows, so the most useful copy is the one kept."""
    top5 = row[_TOP5].strip().lower() == "yes"
    return 4 * top5 + 2 * bool(row[_SUMMARY].strip()) + bool(row[_IDS].strip())


def remove_copies(family: Family, now: dt.datetime) -> int:
    """Leave one file and one Documents row per paper. Returns how many files went.

    Extra files go to Drive's trash, where the family can restore them for 30 days.
    """
    groups: dict[str, list[VaultFile]] = {}
    for file in family.vault_files():
        if file.sha256 and now - file.created >= SETTLE:
            groups.setdefault(file.sha256, []).append(file)
    removed = 0
    for files in groups.values():
        if len(files) > 1:
            removed += _keep_one(family, files, now)
    log_event("copies_removed", count=removed)
    return removed


def _keep_one(family: Family, files: list[VaultFile], now: dt.datetime) -> int:
    ids = {file.file_id for file in files}
    # Row numbers are read fresh for each paper, because removing rows moves the rest up.
    rows = [
        (number, row)
        for number, row in enumerate(family.read_rows("Documents"), start=2)
        if row[_FILE_ID] in ids
    ]
    if not rows:
        return 0  # not in the index at all: leave it alone
    created = {file.file_id: file.created for file in files}
    _, kept = min(rows, key=lambda item: (-_detail(item[1]), created[item[1][_FILE_ID]]))
    extra_rows = [(number, row) for number, row in rows if row is not kept]
    extra_files = [file for file in files if file.file_id != kept[_FILE_ID]]

    _settle_dates(family, {(row[_TITLE], row[_PERSON]) for _, row in rows})
    # Rows go before files: if this stops halfway, tomorrow's run still finds the files.
    family.delete_rows("Documents", [number for number, _ in extra_rows])
    titles = {row[_FILE_ID]: row[_TITLE] for _, row in rows}
    for file in extra_files:
        family.trash_file(file.file_id)
        title = titles.get(file.file_id, kept[_TITLE])
        family.append_rows("Log", [[now.isoformat(timespec="seconds"), BOT, REMOVED, title, ""]])
    return len(extra_files)


def _settle_dates(family: Family, papers: set[tuple[str, str]]) -> None:
    """One live Dates row per due date, so nobody is reminded twice.

    Extra rows are marked done rather than deleted: reminder buttons already sent on
    WhatsApp point at row numbers.
    """
    live: dict[tuple[str, str], list[tuple[int, str]]] = {}
    for number, row in enumerate(family.read_rows("Dates"), start=2):
        title, person, kind, due_on = row[:4]
        status = row[_STATUS].strip().lower()
        if (title, person) in papers and status != "done":
            live.setdefault((kind, due_on), []).append((number, status))
    for entries in live.values():
        entries.sort(key=lambda entry: entry[1] != "confirmed")  # keep a reminder that is on
        for number, _ in entries[1:]:
            family.set_cells(f"Dates!G{number}:G{number}", "done")
