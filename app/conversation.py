"""Text messages and button taps from family members: questions, requests, reminder choices."""

import datetime as dt
import re
from typing import Final

from app import replies
from app.answer import Answerer, IndexedDoc
from app.family import Family
from app.intake import INDIA, MAX_MEDIA_BYTES, REMIND_NO, REMIND_YES
from app.log import log_event
from app.masking import scrub
from app.sheet import Member
from app.whatsapp import IncomingMessage, Messenger

MAX_SENDS: Final = 3
# Only the Status column of the Dates tab may be changed from a button.
_STATUS_RANGE: Final = re.compile(r"Dates!G\d{1,5}:G\d{1,5}")


def load_docs(family: Family) -> list[IndexedDoc]:
    """Documents rows joined with their Dates rows, numbered for the model."""
    dates: dict[tuple[str, str], list[str]] = {}
    for title, person, kind, due_on, amount, _, status in family.read_rows("Dates"):
        label = f"{kind} {due_on}" + (f" (Rs {amount})" if amount else "")
        if status == "confirmed":
            label += " [reminder on]"
        dates.setdefault((title, person), []).append(label)
    docs: list[IndexedDoc] = []
    for row in family.read_rows("Documents"):
        added_on, person, category, title, link, file_id = row[:6]
        if not title or not file_id:
            continue
        docs.append(
            IndexedDoc(
                ref=len(docs) + 1,
                person=person,
                category=category,
                title=title,
                added_on=added_on,
                file_id=file_id,
                link=link,
                sensitive=row[7].strip().lower() == "yes",
                summary=row[11],
                dates=tuple(dates.get((title, person), [])),
            )
        )
    return docs


def handle_button(
    family: Family, messenger: Messenger, member: Member, message: IncomingMessage
) -> None:
    button = message.button_id or ""
    for prefix, turn_on in ((REMIND_YES, True), (REMIND_NO, False)):
        if button.startswith(prefix):
            cells = button.removeprefix(prefix)
            if not _STATUS_RANGE.fullmatch(cells):
                break
            if turn_on:
                family.set_cells(cells, "confirmed")
            log_event("reminder_choice", wa_message_id=message.id, action=str(turn_on).lower())
            reply = replies.REMINDERS_ON if turn_on else replies.REMINDERS_OFF
            messenger.send_text(member.number, replies.in_language(reply, member.language))
            return
    log_event("button_unknown", wa_message_id=message.id)


def handle_text(
    family: Family,
    messenger: Messenger,
    answerer: Answerer,
    member: Member,
    message: IncomingMessage,
    now: dt.datetime | None = None,
) -> None:
    moment = now or dt.datetime.now(INDIA)
    question = (message.text or "").strip()
    docs = load_docs(family)
    by_ref = {doc.ref: doc for doc in docs}
    route = answerer.route(question, member.name, member.language, docs, moment.date())
    matches = [by_ref[ref] for ref in route.refs if ref in by_ref]
    log_event(
        "question_routed",
        wa_message_id=message.id,
        action=route.intent,
        count=len(matches),
        status="file" if route.needs_file else "index",
    )

    if route.intent == "send":
        if not matches:
            messenger.send_text(
                member.number, replies.in_language(replies.NOT_FOUND, member.language)
            )
            return
        for doc in matches[:MAX_SENDS]:
            _send_doc(family, messenger, member, doc, message.id, moment)
        return

    if route.intent == "answer" and route.needs_file and matches:
        doc = matches[0]
        data, mime, _ = family.read_file(doc.file_id, MAX_MEDIA_BYTES)
        answer = answerer.read_and_answer(question, member.language, doc, data, mime)
        del data
        _log(family, moment, member, "read", doc.title, message.id)
        messenger.send_text(member.number, scrub(answer, [], stray=False) or route.reply)
        return

    messenger.send_text(member.number, route.reply)


def _send_doc(
    family: Family,
    messenger: Messenger,
    member: Member,
    doc: IndexedDoc,
    message_id: str,
    moment: dt.datetime,
) -> None:
    if doc.sensitive:
        # ID and bank papers never travel through WhatsApp: a Drive link only.
        text = replies.in_language(replies.SENSITIVE_LINK, member.language)
        messenger.send_text(member.number, text.format(title=doc.title, link=doc.link))
        _log(family, moment, member, "link", doc.title, message_id)
        return
    data, mime, name = family.read_file(doc.file_id, MAX_MEDIA_BYTES)
    messenger.send_document(member.number, data, mime, name)
    del data
    _log(family, moment, member, "sent", doc.title, message_id)


def _log(
    family: Family, moment: dt.datetime, member: Member, action: str, title: str, message_id: str
) -> None:
    family.append_rows(
        "Log", [[moment.isoformat(timespec="seconds"), member.name, action, title, message_id]]
    )
