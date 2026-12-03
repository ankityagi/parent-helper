import base64
import json

import pytest

from app.log import REDACTED, clean_fields, log_event


def test_only_allowlisted_fields_survive() -> None:
    cleaned = clean_fields({"wa_message_id": "wamid.1", "text": "Papa's PAN is ABCDE1234F"})
    assert cleaned == {"wa_message_id": "wamid.1", "text": REDACTED}


def test_file_bytes_and_base64_are_never_logged() -> None:
    blob = base64.b64encode(b"%PDF-1.7 " * 40).decode()
    cleaned = clean_fields({"status": b"%PDF-1.7", "action": blob})
    assert cleaned == {"status": REDACTED, "action": REDACTED}


def test_long_values_are_dropped() -> None:
    assert clean_fields({"action": "x " * 100}) == {"action": REDACTED}


def test_log_line_is_json(capsys: pytest.CaptureFixture[str]) -> None:
    log_event("webhook_received", count=2, text="secret words")
    line = json.loads(capsys.readouterr().out)
    assert line["event"] == "webhook_received"
    assert line["count"] == 2
    assert line["text"] == REDACTED
