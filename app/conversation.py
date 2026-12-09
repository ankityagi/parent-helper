"""Text messages and button taps: questions, requests, facts to keep, reminder choices."""

import datetime as dt
import re
from typing import Final

from app import replies
from app.answer import Answerer, IndexedDoc, IndexedFact, NewFact
from app.family import Family
from app.intake import INDIA, MAX_MEDIA_BYTES, REMIND_NO, REMIND_YES
from app.log import log_event
from app.masking import is_secret, looks_like_id, mask_sensitive_text, scrub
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


def load_facts(family: Family) -> list[IndexedFact]:
    """Facts rows, numbered for the model. Sensitive values are masked before it sees them."""
    facts: list[IndexedFact] = []
    for added_on, person, topic, value, sensitive, added_by in family.read_rows("Facts"):
        if not value.strip():
            continue
        is_sensitive = sensitive.strip().lower() == "yes"
        facts.append(
            IndexedFact(
                ref=len(facts) + 1,
                person=person,
                topic=topic,
                value=mask_sensitive_text(value) if is_sensitive else value,
                sensitive=is_sensitive,
                added_on=added_on,
                added_by=added_by,
            )
        )
    return facts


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
    people: list[str],
    now: dt.datetime | None = None,
) -> None:
    moment = now or dt.datetime.now(INDIA)
    question = (message.text or "").strip()
    docs = load_docs(family)
    facts = load_facts(family)
    by_ref = {doc.ref: doc for doc in docs}
    route = answerer.route(
        question, member.name, member.language, docs, facts, people, moment.date()
    )
    matches = [by_ref[ref] for ref in route.refs if ref in by_ref]
    log_event(
        "question_routed",
        wa_message_id=message.id,
        action=route.intent,
        count=len(matches),
        status="file" if route.needs_file else "index",
    )

    if route.intent == "remember":
        _save_facts(family, messenger, member, route.facts, message.id, moment, route.reply)
        return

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

    reply = route.reply
    by_fact = {fact.ref: fact for fact in facts}
    used = [by_fact[ref] for ref in route.fact_refs if ref in by_fact]
    secret = [fact for fact in used if fact.sensitive]
    if secret:
        # Like ID papers, full id numbers never travel through WhatsApp: a Sheet link only.
        text = replies.in_language(replies.SENSITIVE_FACT_LINK, member.language)
        reply = f"{reply}\n\n{text.format(link=family.tab_link('Facts'))}"
        for fact in secret:
            _log(family, moment, member, "link", fact.topic, message.id)
    messenger.send_text(member.number, reply)


def _save_facts(
    family: Family,
    messenger: Messenger,
    member: Member,
    new_facts: list[NewFact],
    message_id: str,
    moment: dt.datetime,
    fallback: str = "",
) -> None:
    keep = [fact for fact in new_facts if fact.value.strip()]
    if not keep:
        # The model said "remember" but found nothing to keep: say what it did write, or ask.
        log_event("facts_empty", wa_message_id=message_id)
        text = fallback or replies.in_language(replies.NOTHING_TO_SAVE, member.language)
        messenger.send_text(member.number, text)
        return
    if any(is_secret(fact.topic, fact.value) for fact in keep):
        log_event("facts_refused", wa_message_id=message_id, count=len(keep))
        messenger.send_text(member.number, replies.in_language(replies.NO_SECRETS, member.language))
        return
    today = moment.date().isoformat()
    rows: list[list[str]] = []
    items: list[str] = []
    for fact in keep:
        sensitive = fact.sensitive or looks_like_id(fact.topic, fact.value)
        person = fact.person.strip() or member.name
        rows.append(
            [today, person, fact.topic, fact.value, "yes" if sensitive else "no", member.name]
        )
        shown = mask_sensitive_text(fact.value) if sensitive else fact.value
        items.append(f"{fact.topic} ({person}): {shown}")
    family.append_rows("Facts", rows)
    family.append_rows(
        "Log",
        [
            [moment.isoformat(timespec="seconds"), member.name, "saved", fact.topic, message_id]
            for fact in keep
        ],
    )
    log_event("facts_saved", wa_message_id=message_id, count=len(rows))
    messenger.send_text(member.number, replies.saved(items, member.language))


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
