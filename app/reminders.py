"""Which dates get a reminder, and when.

The model finds the dates on a paper and says whether each is worth a reminder. The
rules here have the last word, and decide how early the family hears about it.
"""

import datetime as dt
from typing import Final

from app.llm import Confidence, DueDate

BIRTHDAY: Final = "birthday"
EXPIRY: Final = "expiry"

DEFAULT_DAYS: Final = (30, 7, 1)
# How many days before the date to remind; 0 is the day itself.
_DAYS: Final[dict[str, tuple[int, ...]]] = {
    EXPIRY: (180, 90, 30, 7),  # a passport or licence can take months to renew
    BIRTHDAY: (2, 0),
}
# Always worth it, whatever the model thinks.
_ALWAYS: Final = frozenset({EXPIRY, BIRTHDAY})


def _days(kind: str, days_left: int) -> tuple[int, ...]:
    days = _DAYS.get(kind, DEFAULT_DAYS)
    if any(day < days_left for day in days) or kind == BIRTHDAY:
        return days
    # Found too late for all of them: remind tomorrow, and on the day.
    return (*days, *sorted({max(days_left - 1, 0), 0}, reverse=True))


def days_cell(kind: str, days_left: int) -> str:
    """The Dates tab's "Remind days" cell, e.g. "30,7,1"."""
    return ",".join(str(day) for day in _days(kind, days_left))


def days_ahead(kind: str, days_left: int) -> tuple[int, ...]:
    """The reminders still to come, for the receipt."""
    days = _days(kind, days_left)
    return days if kind == BIRTHDAY else tuple(day for day in days if day < days_left) or (0,)


def turn_on(due: DueDate, confidence: Confidence) -> bool:
    """Whether to switch the reminder on without asking. Never for a date that may be misread."""
    return confidence != "low" and (due.worth_reminding or due.kind in _ALWAYS)


def still_ahead(due: DueDate, today: dt.date) -> bool:
    return due.kind == BIRTHDAY or due.due_on >= today


def next_date(kind: str, on: dt.date, today: dt.date) -> dt.date:
    """When the date comes round next. Only birthdays repeat; they are kept as the birth date."""
    if kind.strip().lower() != BIRTHDAY:
        return on
    this_year = _in_year(on, today.year)
    return this_year if this_year >= today else _in_year(on, today.year + 1)


def _in_year(on: dt.date, year: int) -> dt.date:
    try:
        return on.replace(year=year)
    except ValueError:  # 29 February
        return dt.date(year, 2, 28)


def same_birthday(person: str, on: str, other_person: str, other_on: str) -> bool:
    """Every ID card shows a birth date, so the same one turns up again and again.

    The same name is the same birthday even if two papers print different dates. A shared
    first name ("Ramesh", "Ramesh Tyagi") also needs the same day and month.
    """
    one, other = person.casefold().split(), other_person.casefold().split()
    if not one or not other:
        return False
    return one == other or (one[0] == other[0] and on.strip()[5:] == other_on.strip()[5:])
