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
from app.intake import (
    FAMILY_FOLDER,
    MAX_MEDIA_BYTES,
    add_dates,
    known_people,
    resolve_person,
)
from app.llm import DueDate, Extractor, Unreadable
from app.log import log_event
from app.reminders import BIRTHDAY, DEFAULT_DAYS, days_cell, still_ahead, turn_on
from app.sheet import TABS, Member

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
    family: Family, extractor: Extractor, members: dict[str, Member], today: dt.date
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
                read += _scan(family, extractor, members, row, today)
            except Exception as error:
                log_event("scan_failed", severity="WARNING", error_type=type(error).__name__)
        log_event("papers_scanned", count=read)
        return Scanned(read=read, left=len(rows) - read)


def _scan(
    family: Family,
    extractor: Extractor,
    members: dict[str, Member],
    row: list[str],
    today: dt.date,
) -> bool:
    title, person, file_id = row[_TITLE], row[_PERSON], row[_FILE_ID]
    people = known_people(family, members)
    data, mime, name = family.read_file(file_id, MAX_MEDIA_BYTES)
    extraction = extractor.extract(data, mime, people, None, name, today)
    del data
    if isinstance(extraction, Unreadable):
        return False
    if person == FAMILY_FOLDER and extraction.confidence != "low":
        person = resolve_person(extraction.person, people)
        if person != FAMILY_FOLDER:
            _name_owner(family, file_id, title, person)
    paper_dates = {due.due_on.isoformat() for due in extraction.dates}
    new: list[DueDate] = []
    for due in extraction.dates:
        if still_ahead(due, today) and not _update_known(
            family, title, person, due, turn_on(due, extraction.confidence), today, paper_dates
        ):
            new.append(due)
    add_dates(family, title, person, new, extraction.confidence, today)
    family.mark_dates_read(file_id)
    return True


def _name_owner(family: Family, file_id: str, title: str, person: str) -> None:
    """A paper filed under "Family" that shows whose it is: put the name in the Sheet."""
    for number, cells in enumerate(family.read_rows("Dates"), start=2):
        if cells[:2] == [title, FAMILY_FOLDER]:
            family.set_cells(f"Dates!B{number}:B{number}", person)
    # Last, so a run that stops halfway does the Dates rows again.
    for number, cells in enumerate(family.read_rows("Documents"), start=2):
        if cells[_FILE_ID] == file_id:
            family.set_cells(f"Documents!B{number}:B{number}", person)


def _swapped(on: dt.date) -> str:
    """1 April for 4 January: how a US date reads when taken as day first."""
    try:
        return on.replace(month=on.day, day=on.month).isoformat()
    except ValueError:
        return ""


def _update_known(
    family: Family,
    title: str,
    person: str,
    due: DueDate,
    on: bool,
    today: dt.date,
    paper_dates: set[str],
) -> bool:
    """Bring a date we already have up to date. False when it isn't in the Dates tab."""
    if due.kind == BIRTHDAY:
        return False  # add_dates skips the ones we have
    old_days = ",".join(str(day) for day in DEFAULT_DAYS)
    new_days = days_cell(due.kind, (due.due_on - today).days)
    right = due.due_on.isoformat()
    rows = [
        (number, cells, cells[3].strip())
        for number, cells in enumerate(family.read_rows("Dates"), start=2)
        if cells[:2] == [title, person]
    ]
    if any(saved == right for _, _, saved in rows):
        wanted = right
    else:
        # Saved the wrong way round, unless the paper really has that date as well.
        wanted = _swapped(due.due_on)
        if wanted in paper_dates:
            return False
    known = False
    for number, cells, saved in rows:
        if saved != wanted:
            continue
        known = True
        status = cells[6].strip().lower()
        if status == "done":
            continue
        if saved != right:
            family.set_cells(f"Dates!D{number}:D{number}", right)
        if cells[2] != due.kind:
            family.set_cells(f"Dates!C{number}:C{number}", due.kind)
        # Days someone chose in the Sheet stay as they are.
        if cells[5].replace(" ", "") == old_days != new_days:
            family.set_cells(f"Dates!F{number}:F{number}", new_days)
        if on and status != "confirmed":
            family.set_cells(f"Dates!G{number}:G{number}", "confirmed")
    return known
