"""Mask id numbers in code before anything reaches the Sheet or a reply.

The model is asked to keep ids out of titles, but we never rely on that: every
id it reported, and any long run of digits, is cut down to its last 4.
"""

import re
from typing import Final

_LONG_NUMBER: Final = re.compile(r"(?:[A-Za-z]*\d[\dA-Za-z \-/]{4,}\d[A-Za-z]*)")
_DATE_LIKE: Final = re.compile(
    r"\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}|\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{4} ?- ?\d{2,4}"
)
MIN_ID_CHARS: Final = 6
# Free text: a run with this many digits is treated as an id unless it looks like a date.
MIN_FREE_TEXT_DIGITS: Final = 8


def _compact(raw: str) -> str:
    return "".join(ch for ch in raw if ch.isalnum())


def mask_id(raw: str) -> str:
    """'1234 5678 9012' -> 'xxxx9012'. Short values are hidden completely."""
    compact = _compact(raw)
    if len(compact) < MIN_ID_CHARS:
        return "xxxx"
    return "xxxx" + compact[-4:]


def mask_ids(ids: list[str]) -> str:
    """The Sheet's "Masked ids" cell: each id cut to its last 4, comma-separated."""
    masked = [mask_id(raw) for raw in ids if _compact(raw)]
    return ", ".join(dict.fromkeys(masked))


def scrub(text: str, ids: list[str], stray: bool = True) -> str:
    """Remove the given ids, and (with stray) anything that looks like an id, from text.

    Summaries keep stray=False so an agent's or branch's phone number survives.
    """
    for raw in sorted(ids, key=len, reverse=True):
        if len(_compact(raw)) >= MIN_ID_CHARS:
            text = text.replace(raw, mask_id(raw))
    if not stray:
        return text

    def replace(match: re.Match[str]) -> str:
        found = match.group(0)
        digits = sum(ch.isdigit() for ch in found)
        if digits < MIN_FREE_TEXT_DIGITS or _DATE_LIKE.fullmatch(found.strip()):
            return found
        return mask_id(found)

    return _LONG_NUMBER.sub(replace, text)
