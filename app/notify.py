"""Messages the bot starts itself: filing notices to the family, and due-date reminders.

These go outside WhatsApp's 24-hour reply window, so they use approved templates
(docs/templates.md). Template values are titles, names and dates from the Index,
never message text.
"""

import datetime as dt
from typing import Final

from app.family import Family
from app.log import log_event
from app.reminders import BIRTHDAY, DEFAULT_DAYS, next_date, same_birthday
from app.sheet import Member
from app.whatsapp import Messenger, SendError

# Meta moved the first versions to Marketing and won't move them back, so these
# are fresh Utility templates under new names (docs/templates.md).
FILED_TEMPLATE: Final = "doc_filed_v2"
REMINDER_TEMPLATE: Final = "doc_reminder_v2"
BIRTHDAY_TEMPLATE: Final = "birthday_reminder"
NOT_APPROVED: Final = 132001  # Meta: the template doesn't exist in that language (yet)


def template_language(member: Member) -> str:
    """Meta language code for a member: Hindi script for hindi, English otherwise."""
    return "hi" if member.language == "hindi" else "en"


def first_name(name: str) -> str:
    return name.split()[0] if name.split() else name


def tell_family_about_filing(
    messenger: Messenger,
    filer: Member,
    members: dict[str, Member],
    title: str,
    person: str,
) -> int:
    """Send the doc_filed notice to every other member. Returns how many were sent."""
    sent = 0
    for member in members.values():
        if member.name == filer.name:
            continue
        try:
            language = template_language(member)
            messenger.send_template(
                member.number,
                FILED_TEMPLATE,
                language,
                [first_name(filer.name), title, first_name(person)],
            )
            sent += 1
        except SendError as error:
            log_event(
                "notify_failed",
                severity="WARNING",
                action="filed",
                http_status=error.http_status,
                error_code=error.error_code,
            )
    return sent


def _remind_days(raw: str) -> set[int]:
    days = {int(part) for part in raw.replace(" ", "").split(",") if part.isdigit()}
    return days or set(DEFAULT_DAYS)


def _birthday_when(due: dt.date, days_left: int, language: str) -> str:
    day = due.strftime("%d %b")
    if language == "hi":
        return {0: "आज", 1: "कल"}.get(days_left, f"{days_left} दिन बाद, {day} को")
    return {0: "today", 1: "tomorrow"}.get(days_left, f"in {days_left} days, on {day}")


def _send_birthday(
    messenger: Messenger, number: str, language: str, person: str, due: dt.date, days_left: int
) -> None:
    name = first_name(person)
    try:
        when = _birthday_when(due, days_left, language)
        messenger.send_template(number, BIRTHDAY_TEMPLATE, language, [name, when])
    except SendError as error:
        if error.error_code != NOT_APPROVED:
            raise
        # Until Meta approves the birthday template: stiffer words, but nobody misses the day.
        what = "जन्मदिन" if language == "hi" else "birthday reminder"
        params = [what, name, due.strftime("%d %b %Y"), str(days_left)]
        messenger.send_template(number, REMINDER_TEMPLATE, language, params)


def send_due_reminders(
    family: Family, messenger: Messenger, members: dict[str, Member], today: dt.date
) -> int:
    """Remind everyone about confirmed dates that are as far away as their row says."""
    sent = 0
    log_rows: list[list[str]] = []
    birthdays: list[tuple[str, str]] = []
    for title, person, kind, due_on, _, remind_days, status in family.read_rows("Dates"):
        if status.strip().lower() != "confirmed":
            continue
        try:
            due = next_date(kind, dt.date.fromisoformat(due_on.strip()), today)
        except ValueError:
            log_event("reminder_bad_date", severity="WARNING", action="skip")
            continue
        days_left = (due - today).days
        if days_left not in _remind_days(remind_days):
            continue
        birthday = kind.strip().lower() == BIRTHDAY
        if birthday:
            if any(same_birthday(person, due_on, *other) for other in birthdays):
                continue
            birthdays.append((person, due_on))
        what = f"{title} {kind}".strip()
        for member in members.values():
            if birthday and same_birthday(person, due_on, member.name, due_on):
                continue  # don't tell someone about their own birthday
            try:
                language = template_language(member)
                if birthday:
                    _send_birthday(messenger, member.number, language, person, due, days_left)
                else:
                    messenger.send_template(
                        member.number,
                        REMINDER_TEMPLATE,
                        language,
                        [what, first_name(person), due.strftime("%d %b %Y"), str(days_left)],
                    )
                sent += 1
                log_rows.append([today.isoformat(), member.name, "reminded", title, ""])
            except SendError as error:
                log_event(
                    "notify_failed",
                    severity="WARNING",
                    action="reminder",
                    http_status=error.http_status,
                    error_code=error.error_code,
                )
    family.append_rows("Log", log_rows)
    log_event("reminders_sent", count=sent)
    return sent
