"""A logger that can only write an allowlist of small, harmless fields.

The privacy promise is that no document, image or message text ever lands on our
side, and logs are the easiest place for that to leak. So callers can't log free
text: every field must be on the allowlist, and values that look like file data
are replaced before anything is written.
"""

import json
import re
import sys
import time
from typing import Final

ALLOWED_FIELDS: Final = frozenset(
    {
        "wa_message_id",
        "message_type",
        "member_role",
        "known_sender",
        "status",
        "count",
        "action",
        "error_code",
        "http_status",
        "duration_ms",
        "path",
        "error_type",
    }
)

MAX_VALUE_LENGTH: Final = 120
REDACTED: Final = "[redacted]"
# Long unbroken runs of base64-ish characters are almost certainly file data or tokens.
_BLOB_RE: Final = re.compile(r"[A-Za-z0-9+/=_-]{60,}")

Scalar = str | int | float | bool | None


def clean_fields(fields: dict[str, object]) -> dict[str, Scalar]:
    """Return only allowlisted fields, with anything risky replaced by a marker."""
    cleaned: dict[str, Scalar] = {}
    for key, value in fields.items():
        if key not in ALLOWED_FIELDS:
            cleaned[key] = REDACTED
            continue
        if value is None or isinstance(value, bool | int | float):
            cleaned[key] = value
        elif isinstance(value, str):
            too_long = len(value) > MAX_VALUE_LENGTH
            cleaned[key] = REDACTED if too_long or _BLOB_RE.search(value) else value
        else:
            # bytes, buffers, dicts, objects: never logged.
            cleaned[key] = REDACTED
    return cleaned


def log_event(event: str, severity: str = "INFO", **fields: object) -> None:
    """Write one structured line that Cloud Logging understands."""
    record = {
        "severity": severity,
        "event": event,
        "time": round(time.time(), 3),
        **clean_fields(fields),
    }
    sys.stdout.write(json.dumps(record) + "\n")
    sys.stdout.flush()
