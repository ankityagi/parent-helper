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


# A single word of 6+ letters and digits with 4+ digits in it: a PAN, policy or account number.
_ID_TOKEN: Final = re.compile(r"\b(?=(?:[A-Za-z\-/]*\d){4})[A-Za-z0-9][A-Za-z0-9\-/]{5,}\b")
_GROUPED_DIGITS: Final = re.compile(r"\b\d{2,6}(?:[ \-]\d{2,6})+\b")
_PAN: Final = re.compile(r"\b[A-Za-z]{5}\d{4}[A-Za-z]\b")
_AADHAAR: Final = re.compile(r"\b\d{4}[ \-]?\d{4}[ \-]?\d{4}\b")
_ID_WORDS: Final = re.compile(
    r"aadha+r|\bpan\b|passport|account|\ba/?c\b|policy (?:no|number)|voter|licen[cs]e|\buan\b"
    r"|\bpf\b|demat|folio|customer id|card (?:no|number)|\bcif\b|\bssn\b",
    re.IGNORECASE,
)
_SECRET_WORDS: Final = re.compile(
    r"password|passcode|\bpin\b|\bmpin\b|\botp\b|\bcvv\b|\bupi pin\b", re.IGNORECASE
)


def mask_sensitive_text(text: str) -> str:
    """'PAN ABCDE1234F' -> 'PAN xxxx234F': every id-like number cut to its last 4."""

    def grouped(match: re.Match[str]) -> str:
        found = match.group(0)
        if sum(ch.isdigit() for ch in found) < MIN_FREE_TEXT_DIGITS or _DATE_LIKE.fullmatch(found):
            return found
        return mask_id(found)

    def token(match: re.Match[str]) -> str:
        found = match.group(0)
        return found if _DATE_LIKE.fullmatch(found) else mask_id(found)

    return _ID_TOKEN.sub(token, _GROUPED_DIGITS.sub(grouped, text))


def looks_like_id(topic: str, value: str) -> bool:
    """Code's own check, on top of the model's flag, for facts that are id numbers."""
    return bool(_ID_WORDS.search(topic) or _PAN.search(value) or _AADHAAR.search(value))


def is_secret(topic: str, value: str) -> bool:
    """Passwords, PINs, OTPs and CVVs are never saved anywhere."""
    return bool(_SECRET_WORDS.search(topic) or _SECRET_WORDS.search(value))
