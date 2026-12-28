"""Read papers that were filed before the bot looked for expiry dates and birthdays.

Each paper is read from Drive into memory once, its dates go to the Dates tab, and a
mark on the Drive file says it's done. Papers filed from now on carry the mark already.
"""

import datetime as dt
import threading
import time
from dataclasses import dataclass
from typing import Final

from app.family import Family
from app.intake import MAX_MEDIA_BYTES, add_dates
from app.llm import DueDate, Extractor, Unreadable
from app.log import log_event
from app.reminders import BIRTHDAY, DEFAULT_DAYS, days_cell, still_ahead, turn_on
from app.sheet import TABS

# Stay well inside Cloud Scheduler's 3-minute limit; what's left waits for the next run.
SCAN_SECONDS: Final = 90.0

_DOC: Final = TABS["Documents"]
_PERSON, _TITLE, _FILE_ID = (_DOC.index(name) for name in ("Person", "Title", "File id"))
_ONE_AT_A_TIME: Final = threading.Lock()


@dataclass(frozen=True)
class Scanned:
    read: int
    left: int


def scan_filed_papers(
    family: Family, extractor: Extractor, people: list[str], today: dt.date
) -> Scanned:
    """Read as many unread papers as fit in the time. One that fails is tried next run."""
    with _ONE_AT_A_TIME:
        unread = {file.file_id for file in family.vault_files() if not file.dates_read}
        rows = [row for row in family.read_rows("Documents") if row[_FILE_ID] in unread]
        read = 0
        stop_at = time.monotonic() + SCAN_SECONDS
        for row in rows:
            if time.monotonic() >= stop_at:
                break
            try:
                read += _scan(family, extractor, people, row, today)
            except Exception as error:
                log_event("scan_failed", severity="WARNING", error_type=type(error).__name__)
        log_event("papers_scanned", count=read)
        return Scanned(read=read, left=len(rows) - read)


def _scan(
    family: Family, extractor: Extractor, people: list[str], row: list[str], today: dt.date
) -> bool:
    title, person, file_id = row[_TITLE], row[_PERSON], row[_FILE_ID]
    data, mime, name = family.read_file(file_id, MAX_MEDIA_BYTES)
    extraction = extractor.extract(data, mime, people, None, name, today)
    del data
    if isinstance(extraction, Unreadable):
        return False
    new: list[DueDate] = []
    for due in extraction.dates:
        if still_ahead(due, today) and not _update_known(
            family, title, person, due, turn_on(due, extraction.confidence)
        ):
            new.append(due)
    add_dates(family, title, person, new, extraction.confidence)
    family.mark_dates_read(file_id)
    return True


def _update_known(family: Family, title: str, person: str, due: DueDate, on: bool) -> bool:
    """Bring a date we already have up to date. False when it isn't in the Dates tab."""
    if due.kind == BIRTHDAY:
        return False  # add_dates skips the ones we have
    old_days = ",".join(str(day) for day in DEFAULT_DAYS)
    known = False
    for number, cells in enumerate(family.read_rows("Dates"), start=2):
        if cells[:2] != [title, person] or cells[3].strip() != due.due_on.isoformat():
            continue
        known = True
        status = cells[6].strip().lower()
        if status == "done":
            continue
        if cells[2] != due.kind:
            family.set_cells(f"Dates!C{number}:C{number}", due.kind)
        # Days someone chose in the Sheet stay as they are.
        if cells[5].replace(" ", "") == old_days != days_cell(due.kind):
            family.set_cells(f"Dates!F{number}:F{number}", days_cell(due.kind))
        if on and status != "confirmed":
            family.set_cells(f"Dates!G{number}:G{number}", "confirmed")
    return known
