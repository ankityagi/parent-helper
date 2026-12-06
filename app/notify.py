"""Messages the bot starts itself: filing notices to the family, and due-date reminders.

These go outside WhatsApp's 24-hour reply window, so they use approved templates
(docs/templates.md). Template values are titles, names and dates from the Index,
never message text.
"""

import datetime as dt
from typing import Final

from app.family import Family
from app.log import log_event
from app.sheet import Member
from app.whatsapp import Messenger, SendError

FILED_TEMPLATE: Final = "doc_filed"
REMINDER_TEMPLATE: Final = "doc_reminder"
# Meta moved the first Hindi versions to Marketing and won't move them back, so
# Hindi uses fresh Utility templates under new names (docs/templates.md).
_HINDI_NAMES: Final = {FILED_TEMPLATE: "doc_filed_v2", REMINDER_TEMPLATE: "doc_reminder_v2"}
DEFAULT_REMIND_DAYS: Final = (30, 7, 1)


def template_language(member: Member) -> str:
    """Meta language code for a member: Hindi script for hindi, English otherwise."""
    return "hi" if member.language == "hindi" else "en"


def template_name(template: str, language: str) -> str:
    """The approved template name for this language."""
    return _HINDI_NAMES.get(template, template) if language == "hi" else template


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
                template_name(FILED_TEMPLATE, language),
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
    return days or set(DEFAULT_REMIND_DAYS)


def send_due_reminders(
    family: Family, messenger: Messenger, members: dict[str, Member], today: dt.date
) -> int:
    """Remind everyone about confirmed dates that are 30, 7 or 1 day away (per row)."""
    sent = 0
    log_rows: list[list[str]] = []
    for title, person, kind, due_on, _, remind_days, status in family.read_rows("Dates"):
        if status.strip().lower() != "confirmed":
            continue
        try:
            due = dt.date.fromisoformat(due_on.strip())
        except ValueError:
            log_event("reminder_bad_date", severity="WARNING", action="skip")
            continue
        days_left = (due - today).days
        if days_left not in _remind_days(remind_days):
            continue
        what = f"{title} {kind}".strip()
        for member in members.values():
            try:
                language = template_language(member)
                messenger.send_template(
                    member.number,
                    template_name(REMINDER_TEMPLATE, language),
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
