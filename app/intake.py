"""Intake: a family member sends a file; it goes to their Drive and a row goes to the Index.

Bytes move WhatsApp -> memory -> Drive (and to Claude for reading) inside this
one call, then are dropped. Nothing is written to disk and nothing is logged
but ids and counts.
"""

import datetime as dt
import mimetypes
import re
from dataclasses import dataclass
from typing import Final
from zoneinfo import ZoneInfo

from app import replies
from app.dedupe import Copy, checksum, filing_lock, find_copy
from app.family import Family
from app.llm import Extraction, Extractor
from app.log import log_event
from app.masking import mask_ids, scrub
from app.sheet import Member, status_range
from app.whatsapp import IncomingMessage, Media, MediaTooLarge, Messenger

FILEABLE_TYPES: Final = frozenset({"document", "image"})
MAX_MEDIA_BYTES: Final = 20 * 1024 * 1024
MAX_TITLE: Final = 80
REMIND_DAYS: Final = "30,7,1"
FAMILY_FOLDER: Final = "Family"  # where documents go when the person isn't clear
INDIA: Final = ZoneInfo("Asia/Kolkata")
REMIND_YES: Final = "remind:yes:"
REMIND_NO: Final = "remind:no:"
ADDED: Final = "added"  # the Log tab's action for a filed document
SENT_AGAIN: Final = "sent again"  # and for one that was in the Vault already


@dataclass(frozen=True)
class Filed:
    title: str
    person: str
    file_id: str
    link: str
    extraction: Extraction


def resolve_person(guess: str, members: dict[str, Member]) -> str:
    """Map the model's guess to a Members-tab name; otherwise the shared Family folder."""
    wanted = guess.strip().casefold()
    if not wanted or wanted == "unknown":
        return FAMILY_FOLDER
    names = [member.name for member in members.values()]
    for name in names:
        if name.casefold() == wanted:
            return name
    for name in names:
        first = name.split()[0].casefold() if name.split() else ""
        if first and (first == wanted or first == wanted.split()[0]):
            return name
    # Not a member (e.g. a grandparent without WhatsApp): keep the model's name, cleaned.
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
    extraction = extractor.extract(
        media.data,
        mime,
        [m.name for m in members.values()],
        message.caption,
        message.filename,
        today,
    )
    person = resolve_person(extraction.person, members)
    title = scrub(extraction.title, extraction.ids).strip()[:MAX_TITLE] or "Document"
    if copy is not None:
        # An earlier try uploaded it but stopped before the Documents row: use that file.
        file_id, link = copy.file_id, copy.link
    else:
        file_id, link = family.store_file(
            person, drive_name(today, title, mime, message.filename), mime, media.data
        )

    upcoming = [d for d in extraction.dates if d.due_on >= today]
    # Dates go first: the Documents row is what marks a file as filed, so a retry after a
    # failure here can't take the file for a copy and lose its dates.
    dates_range = family.append_rows(
        "Dates",
        [
            [
                title,
                person,
                due.kind,
                due.due_on.isoformat(),
                str(due.amount_rupees) if due.amount_rupees is not None else "",
                REMIND_DAYS,
                "pending",
            ]
            for due in upcoming
        ],
    )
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
        count=len(upcoming),
        status=extraction.confidence,
    )
    receipt = replies.filed(
        title,
        person,
        [f"{due.kind} {due.due_on.strftime('%d %b %Y')}" for due in upcoming],
        unsure=extraction.confidence == "low",
        language=language,
    )
    if upcoming and dates_range:
        # Offer reminders right away, while the member is in the chat.
        status_cells = status_range("Dates", dates_range)
        messenger.send_buttons(
            member.number,
            f"{receipt}\n\n{replies.in_language(replies.REMIND_OFFER, language)}",
            [
                (f"{REMIND_YES}{status_cells}", replies.in_language(replies.YES, language)),
                (f"{REMIND_NO}{status_cells}", replies.in_language(replies.NO, language)),
            ],
        )
    else:
        messenger.send_text(member.number, receipt)
    return Filed(title=title, person=person, file_id=file_id, link=link, extraction=extraction)
