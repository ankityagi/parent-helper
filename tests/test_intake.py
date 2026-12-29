"""Weekend 2: a document sent on WhatsApp lands in Drive with a row in the Index."""

import builtins
import datetime as dt
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.intake import FAMILY_FOLDER, drive_name, resolve_person
from app.llm import DueDate, Extraction
from app.main import Services, create_app
from app.sheet import Member
from app.whatsapp import Media
from tests.conftest import (
    PAPA,
    FakeExtractor,
    FakeFamily,
    FakeMessenger,
    already_welcomed,
    document_payload,
    make_settings,
    signed,
)

ANKIT = Member(name="Ankit Tyagi", number="14155550100", role="admin", language="english")
MEMBERS = {PAPA.number: PAPA, ANKIT.number: ANKIT}

LIC = Extraction(
    person="Ramesh",
    category="insurance",
    title="LIC Jeevan Anand 123456789",
    dates=[
        DueDate(
            kind="maturity",
            due_on=dt.date(2031, 3, 28),
            worth_reminding=True,
            amount_rupees=500000,
        ),
        DueDate(
            kind="premium",
            due_on=dt.date(2020, 1, 1),
            worth_reminding=True,
            amount_rupees=12000,
        ),
    ],
    ids=["123456789"],
    sensitive=False,
    summary="Sum assured 5 lakh. Agent: 98100 12345. Policy 123456789.",
    confidence="high",
)


def make_client(
    extraction: Extraction = LIC,
    messenger: FakeMessenger | None = None,
    family: FakeFamily | None = None,
) -> tuple[TestClient, FakeMessenger, FakeFamily, FakeExtractor]:
    messenger = messenger or FakeMessenger()
    family = family or FakeFamily(dict(MEMBERS))
    extractor = FakeExtractor(extraction)
    services = Services(
        settings=make_settings(),
        messenger=messenger,
        family=family,
        extractor=extractor,
        welcomed=already_welcomed(family),
    )
    return TestClient(create_app(services)), messenger, family, extractor


def post(client: TestClient, payload: dict[str, Any]) -> None:
    body, headers = signed(payload)
    assert client.post("/webhook", content=body, headers=headers).status_code == 200


def test_document_is_filed_with_masked_ids_and_a_receipt() -> None:
    client, messenger, family, extractor = make_client()
    post(client, document_payload(ANKIT.number))

    [(person, name, mime, data)] = family.stored
    assert person == "Ramesh Tyagi"  # matched to the Members tab
    assert name.endswith("LIC Jeevan Anand xxxx6789.pdf")
    assert mime == "application/pdf"
    assert data == b"%PDF-1.7 fake"

    [doc] = family.rows["Documents"]
    assert doc[1:4] == ["Ramesh Tyagi", "insurance", "LIC Jeevan Anand xxxx6789"]
    assert doc[5] == "file-1"
    assert doc[6] == "xxxx6789"
    assert doc[7:11] == ["no", "no", "confirmed", "Ankit Tyagi"]
    assert doc[11] == "Sum assured 5 lakh. Agent: 98100 12345. Policy xxxx6789."
    assert "123456789" not in "".join(doc)

    # Only the future date becomes a reminder row.
    [due] = family.rows["Dates"]
    assert due[2:7] == ["maturity", "2031-03-28", "500000", "30,7,1", "confirmed"]
    [log] = family.rows["Log"]
    assert log[1:] == ["Ankit Tyagi", "added", "LIC Jeevan Anand xxxx6789", "wamid.doc"]

    # Worth a reminder: it is already on, and one tap turns it off.
    assert messenger.sent == []
    [(to, receipt, buttons)] = messenger.buttons
    assert to == ANKIT.number
    assert receipt.startswith("Filed: LIC Jeevan Anand xxxx6789, Ramesh Tyagi.")
    assert "maturity 28 Mar 2031 (30 days, 7 days and 1 day before)" in receipt
    assert buttons == [("remind:no:Dates!G2:G2", "Turn off")]
    assert extractor.calls[0]["caption"] == "Papa ki LIC"
    assert extractor.calls[0]["filename"] == "scan_0042.pdf"


def test_receipt_is_in_the_senders_language() -> None:
    client, messenger, _, _ = make_client()
    post(client, document_payload(PAPA.number))
    assert messenger.buttons[0][1].startswith("File ho gaya:")
    assert messenger.buttons[0][2][0][1] == "Reminder band karo"


def test_low_confidence_asks_for_a_clearer_copy() -> None:
    unsure = LIC.model_copy(update={"confidence": "low", "person": "unknown", "dates": []})
    client, messenger, family, _ = make_client(unsure)
    post(client, document_payload(ANKIT.number))
    assert family.stored[0][0] == FAMILY_FOLDER
    assert "clearer photo" in messenger.sent[0][1]


def test_photos_are_filed_too() -> None:
    photo = Media(data=b"\xff\xd8 jpeg", mime_type="image/jpeg")
    client, _, family, extractor = make_client(messenger=FakeMessenger(photo))
    post(client, document_payload(ANKIT.number, msg_type="image"))
    assert extractor.calls[0]["mime"] == "image/jpeg"
    assert family.stored[0][1].endswith(".jpg")


def test_oversized_file_gets_a_polite_no() -> None:
    big = Media(data=b"x" * (20 * 1024 * 1024 + 1), mime_type="application/pdf")
    client, messenger, family, extractor = make_client(messenger=FakeMessenger(big))
    post(client, document_payload(ANKIT.number))
    assert family.stored == []
    assert extractor.calls == []
    assert "20 MB" in messenger.sent[0][1]


def test_voice_notes_are_not_filed_yet() -> None:
    client, messenger, family, _ = make_client()
    post(client, document_payload(ANKIT.number, msg_type="audio", caption=None))
    assert family.stored == []
    assert messenger.downloads == []
    assert "photos and documents" in messenger.sent[0][1]


def test_strangers_documents_are_never_downloaded() -> None:
    client, messenger, family, _ = make_client()
    post(client, document_payload("15550009999"))
    assert messenger.downloads == []
    assert family.stored == []
    assert "private family assistant" in messenger.sent[0][1]


class BrokenDriveFamily(FakeFamily):
    def store_file(self, person: str, name: str, mime: str, data: bytes) -> tuple[str, str]:
        raise RuntimeError("drive down")


def test_drive_failure_says_sorry_and_logs_no_content(
    capsys: pytest.CaptureFixture[str],
) -> None:
    client, messenger, _, _ = make_client(family=BrokenDriveFamily(dict(MEMBERS)))
    post(client, document_payload(ANKIT.number))
    assert "couldn't do that" in messenger.sent[0][1]
    out = capsys.readouterr().out
    assert '"event": "intake_failed"' in out
    assert '"error_type": "RuntimeError"' in out
    assert "Papa ki LIC" not in out
    assert "drive down" not in out


def test_intake_never_opens_a_file(monkeypatch: pytest.MonkeyPatch) -> None:
    client, _, family, _ = make_client()

    def no_files(*args: object, **kwargs: object) -> None:
        raise AssertionError("intake tried to open a file")

    monkeypatch.setattr(builtins, "open", no_files)
    post(client, document_payload(ANKIT.number))
    assert family.stored


def test_text_still_gets_the_welcome() -> None:
    from tests.conftest import text_payload

    client, messenger, family, _ = make_client()
    post(client, text_payload(ANKIT.number, "hi"))
    assert family.stored == []
    assert "File papers" in messenger.sent[0][1]


@pytest.mark.parametrize(
    ("guess", "expected"),
    [
        ("Ramesh Tyagi", "Ramesh Tyagi"),
        ("ramesh", "Ramesh Tyagi"),
        ("Ramesh Kumar", "Ramesh Tyagi"),
        ("unknown", FAMILY_FOLDER),
        ("", FAMILY_FOLDER),
        ("Kamla Devi", "Kamla Devi"),
        ("a/b:c", "a b c"),
    ],
)
def test_resolve_person(guess: str, expected: str) -> None:
    assert resolve_person(guess, [member.name for member in MEMBERS.values()]) == expected


def test_drive_name() -> None:
    day = dt.date(2026, 12, 5)
    assert drive_name(day, "PAN card", "image/jpeg", None) == "2026-12-05 PAN card.jpg"
    assert drive_name(day, "Will", "application/pdf", "will.final.PDF") == "2026-12-05 Will.PDF"


def test_receipt_goes_to_the_whatsapp_number_not_the_sheet_spelling() -> None:
    local = Member(name="Ankit Tyagi", number="4155550100", role="admin", language="english")
    plain = LIC.model_copy(update={"dates": []})
    client, messenger, _, _ = make_client(plain, family=FakeFamily({local.number: local}))
    post(client, document_payload("14155550100"))
    assert messenger.sent[0][0] == "14155550100"


def test_other_members_hear_about_the_filing() -> None:
    client, messenger, _, _ = make_client()
    post(client, document_payload(ANKIT.number))
    [(to, name, _, params)] = messenger.templates
    assert (to, name) == (PAPA.number, "doc_filed_v2")
    assert params == ["Ankit", "LIC Jeevan Anand xxxx6789", "Ramesh"]
