"""Intake: a family member sends a file; it goes to their Drive and a row goes to the Index.

Bytes move WhatsApp -> memory -> Drive (and to Claude for reading) inside this
one call, then are dropped. Nothing is written to disk and nothing is logged
but ids and counts.
"""

import datetime as dt
import mimetypes
import re
import threading
from dataclasses import dataclass
from typing import Final
from zoneinfo import ZoneInfo

from app import replies
from app.dedupe import Copy, checksum, filing_lock, find_copy
from app.family import Family
from app.llm import Confidence, DueDate, Extraction, Extractor
from app.log import log_event
from app.masking import mask_ids, scrub
from app.reminders import (
    BIRTHDAY,
    days_ahead,
    days_cell,
    same_birthday,
    still_ahead,
    turn_on,
)
from app.sheet import Member, status_range
from app.whatsapp import IncomingMessage, Media, MediaTooLarge, Messenger

FILEABLE_TYPES: Final = frozenset({"document", "image"})
MAX_MEDIA_BYTES: Final = 20 * 1024 * 1024
MAX_TITLE: Final = 80
FAMILY_FOLDER: Final = "Family"  # where documents go when the person isn't clear
INDIA: Final = ZoneInfo("Asia/Kolkata")
REMIND_YES: Final = "remind:yes:"
REMIND_NO: Final = "remind:no:"
ADDED: Final = "added"  # the Log tab's action for a filed document
SENT_AGAIN: Final = "sent again"  # and for one that was in the Vault already
# Two ID cards filed side by side show the same birth date: add one row, not two.
_DATES_LOCK: Final = threading.Lock()


@dataclass(frozen=True)
class NotedDates:
    on: list[DueDate]  # reminders switched on
    off: list[DueDate]  # noted, but not judged worth a reminder (or hard to read)
    cells: str | None  # Status cells of the rows that are on, else of the ones that are off


@dataclass(frozen=True)
class Filed:
    title: str
    person: str
    file_id: str
    link: str
    extraction: Extraction


def known_people(family: Family, members: dict[str, Member]) -> list[str]:
    """Members first, then anyone else who already has papers in the Vault."""
    names = [member.name for member in members.values()]
    names += [row[1] for row in family.read_rows("Documents") if row[1] != FAMILY_FOLDER]
    return list(dict.fromkeys(name for name in names if name.strip()))


def resolve_person(guess: str, names: list[str]) -> str:
    """Map the model's guess to a name we know; otherwise the shared Family folder."""
    wanted = guess.strip().casefold()
    if not wanted or wanted == "unknown":
        return FAMILY_FOLDER
    for name in names:
        if name.casefold() == wanted:
            return name
    for name in names:
        first = name.split()[0].casefold() if name.split() else ""
        if first and (first == wanted or first == wanted.split()[0]):
            return name
    # Someone new (e.g. a grandparent without WhatsApp): keep the printed name, cleaned.
    return _safe_name(guess)[:40] or FAMILY_FOLDER


def _safe_name(text: str) -> str:
    """Drop characters that make awkward Drive names."""
    return re.sub(r"[\\/:*?\"<>|\n\r\t]+", " ", text).strip()


def _extension(mime: str, filename: str | None) -> str:
    if filename and "." in filename:
        return "." + filename.rsplit(".", 1)[1][:8]
    return mimetypes.guess_extension(mime) or ""


def drive_name(today: dt.date, title: str, mime: str, filename: str | None) -> str:
    return f"{today.isoformat()} {_safe_name(title)}{_extension(mime, filename)}"


def already_filed(family: Family, message_id: str) -> bool:
    """True when an earlier try got as far as the Log row."""
    return any(
        row[2] in (ADDED, SENT_AGAIN) and row[4] == message_id for row in family.read_rows("Log")
    )


def add_dates(
    family: Family,
    title: str,
    person: str,
    dates: list[DueDate],
    confidence: Confidence,
    today: dt.date,
) -> NotedDates:
    """Add rows to the Dates tab, with the reminder already on where it's worth one."""
    with _DATES_LOCK:
        dates = _without_known_birthdays(family, person, dates)
        on = [due for due in dates if turn_on(due, confidence)]
        off = [due for due in dates if not turn_on(due, confidence)]
        landed = {
            status: family.append_rows(
                "Dates", [_date_row(title, person, due, status, today) for due in group]
            )
            for status, group in (("confirmed", on), ("pending", off))
        }
    rows = landed["confirmed"] or landed["pending"]
    return NotedDates(on, off, status_range("Dates", rows) if rows else None)


def _date_row(title: str, person: str, due: DueDate, status: str, today: dt.date) -> list[str]:
    amount = str(due.amount_rupees) if due.amount_rupees is not None else ""
    days = days_cell(due.kind, (due.due_on - today).days)
    return [title, person, due.kind, due.due_on.isoformat(), amount, days, status]


def _without_known_birthdays(family: Family, person: str, dates: list[DueDate]) -> list[DueDate]:
    """One birthday per person, and none for papers we can't put a name to.

    A row that was turned off counts as known, so the next ID card doesn't turn it on again.
    """
    birthdays = [due for due in dates if due.kind == BIRTHDAY]
    if not birthdays:
        return dates
    rest = [due for due in dates if due.kind != BIRTHDAY]
    first = birthdays[0]
    if person == FAMILY_FOLDER or any(
        row[2] == BIRTHDAY and same_birthday(person, first.due_on.isoformat(), row[1], row[3])
        for row in family.read_rows("Dates")
    ):
        return rest
    return [*rest, first]


def file_document(
    family: Family,
    messenger: Messenger,
    extractor: Extractor,
    member: Member,
    members: dict[str, Member],
    message: IncomingMessage,
    now: dt.datetime | None = None,
) -> Filed | None:
    """File one document. Replies to the sender either way; returns what was filed.

    A file that is already in the Vault isn't filed again, so that returns None too.
    """
    language = member.language
    if message.type not in FILEABLE_TYPES or not message.media_id:
        messenger.send_text(member.number, replies.in_language(replies.UNSUPPORTED, language))
        return None
    try:
        media = messenger.download_media(message.media_id, MAX_MEDIA_BYTES)
    except MediaTooLarge:
        log_event("media_too_large", wa_message_id=message.id, message_type=message.type)
        messenger.send_text(member.number, replies.in_language(replies.TOO_LARGE, language))
        return None

    moment = now or dt.datetime.now(INDIA)
    sha256 = checksum(media.data)
    with filing_lock(sha256):
        copy = find_copy(family, sha256)
        if copy is not None and copy.title:
            _already_have(family, messenger, member, message, copy, moment)
            return None
        return _file(family, messenger, extractor, member, members, message, media, copy, moment)


def _already_have(
    family: Family,
    messenger: Messenger,
    member: Member,
    message: IncomingMessage,
    copy: Copy,
    moment: dt.datetime,
) -> None:
    family.append_rows(
        "Log",
        [[moment.isoformat(timespec="seconds"), member.name, SENT_AGAIN, copy.title, message.id]],
    )
    log_event("document_already_filed", wa_message_id=message.id, message_type=message.type)
    messenger.send_text(
        member.number, replies.already_have(copy.title, copy.person, member.language)
    )


def _file(
    family: Family,
    messenger: Messenger,
    extractor: Extractor,
    member: Member,
    members: dict[str, Member],
    message: IncomingMessage,
    media: Media,
    copy: Copy | None,
    moment: dt.datetime,
) -> Filed:
    language = member.language
    mime = media.mime_type or message.mime_type or "application/octet-stream"
    today = moment.date()
    people = known_people(family, members)
    extraction = extractor.extract(
        media.data,
        mime,
        people,
        message.caption,
        message.filename,
        today,
    )
    person = resolve_person(extraction.person, people)
    title = scrub(extraction.title, extraction.ids).strip()[:MAX_TITLE] or "Document"
    if copy is not None:
        # An earlier try uploaded it but stopped before the Documents row: use that file.
        file_id, link = copy.file_id, copy.link
    else:
        file_id, link = family.store_file(
            person, drive_name(today, title, mime, message.filename), mime, media.data
        )

    # Dates go first: the Documents row is what marks a file as filed, so a retry after a
    # failure here can't take the file for a copy and lose its dates.
    ahead = [due for due in extraction.dates if still_ahead(due, today)]
    noted = add_dates(family, title, person, ahead, extraction.confidence, today)
    family.append_rows(
        "Documents",
        [
            [
                today.isoformat(),
                person,
                extraction.category,
                title,
                link,
                file_id,
                mask_ids(extraction.ids),
                "yes" if extraction.sensitive else "no",
                "no",
                "confirmed",
                member.name,
                scrub(extraction.summary, extraction.ids, stray=False),
            ]
        ],
    )
    family.append_rows(
        "Log",
        [[moment.isoformat(timespec="seconds"), member.name, ADDED, title, message.id]],
    )
    log_event(
        "document_filed",
        wa_message_id=message.id,
        message_type=message.type,
        member_role=member.role,
        count=len(noted.on) + len(noted.off),
        status=extraction.confidence,
    )
    receipt = replies.filed(
        title,
        person,
        [
            (due.kind, due.due_on, days_ahead(due.kind, (due.due_on - today).days))
            for due in noted.on
        ],
        [(due.kind, due.due_on) for due in noted.off],
        unsure=extraction.confidence == "low",
        language=language,
    )
    if noted.cells and noted.on:
        # Already on; one tap undoes it.
        turn_off = replies.in_language(replies.TURN_OFF, language)
        messenger.send_buttons(member.number, receipt, [(f"{REMIND_NO}{noted.cells}", turn_off)])
    elif noted.cells:
        messenger.send_buttons(
            member.number,
            f"{receipt}\n\n{replies.in_language(replies.REMIND_OFFER, language)}",
            [
                (f"{REMIND_YES}{noted.cells}", replies.in_language(replies.YES, language)),
                (f"{REMIND_NO}{noted.cells}", replies.in_language(replies.NO, language)),
            ],
        )
    else:
        messenger.send_text(member.number, receipt)
    return Filed(title=title, person=person, file_id=file_id, link=link, extraction=extraction)
