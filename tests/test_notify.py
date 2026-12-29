"""Filing notices to the rest of the family and the daily reminder job."""

import datetime as dt

import pytest
from fastapi.testclient import TestClient

from app.main import Services, create_app
from app.notify import send_due_reminders, tell_family_about_filing
from app.sheet import Member
from app.whatsapp import SendError
from tests.conftest import ADMIN_KEY, PAPA, FakeFamily, FakeMessenger, make_settings

ANKIT = Member(name="Ankit Tyagi", number="14155550100", role="admin", language="english")
MUMMY = Member(name="Sunita Tyagi", number="919800000002", role="parent", language="hindi")
MEMBERS = {m.number: m for m in (ANKIT, PAPA, MUMMY)}
TODAY = dt.date(2026, 12, 6)


def dates_row(due: dt.date, status: str = "confirmed", days: str = "30,7,1") -> list[str]:
    return ["LIC Jeevan Anand", "Ramesh Tyagi", "maturity", due.isoformat(), "", days, status]


def test_filing_notice_goes_to_everyone_else_in_their_language() -> None:
    messenger = FakeMessenger()
    sent = tell_family_about_filing(messenger, ANKIT, MEMBERS, "LIC Jeevan Anand", "Ramesh Tyagi")
    assert sent == 2
    assert (PAPA.number, "doc_filed_v2", "en", ["Ankit", "LIC Jeevan Anand", "Ramesh"]) in (
        messenger.templates
    )
    assert any(t[:3] == (MUMMY.number, "doc_filed_v2", "hi") for t in messenger.templates)
    assert all(t[0] != ANKIT.number for t in messenger.templates)


class FlakyMessenger(FakeMessenger):
    def send_template(self, to: str, name: str, language: str, params: list[str]) -> None:
        if to == PAPA.number:
            raise SendError(400, 132001)  # template not approved yet
        super().send_template(to, name, language, params)


def test_one_failed_notice_does_not_stop_the_others() -> None:
    messenger = FlakyMessenger()
    assert tell_family_about_filing(messenger, ANKIT, MEMBERS, "LIC", "Ramesh") == 1


@pytest.mark.parametrize(("days_ahead", "expected"), [(30, 3), (7, 3), (1, 3), (8, 0), (0, 0)])
def test_reminders_fire_30_7_and_1_day_before(days_ahead: int, expected: int) -> None:
    family = FakeFamily(MEMBERS)
    family.rows = {"Dates": [dates_row(TODAY + dt.timedelta(days=days_ahead))]}
    messenger = FakeMessenger()
    assert send_due_reminders(family, messenger, MEMBERS, TODAY) == expected
    if expected:
        to, name, language, params = messenger.templates[0]
        assert name == "doc_reminder_v2"
        assert params[1:] == [
            "Ramesh",
            (TODAY + dt.timedelta(days=days_ahead)).strftime("%d %b %Y"),
            str(days_ahead),
        ]
        assert len(family.rows["Log"]) == expected


def test_only_confirmed_dates_are_reminded() -> None:
    family = FakeFamily(MEMBERS)
    family.rows = {"Dates": [dates_row(TODAY + dt.timedelta(days=7), status="pending")]}
    assert send_due_reminders(family, FakeMessenger(), MEMBERS, TODAY) == 0


def test_a_kid_can_change_the_remind_days_in_the_sheet() -> None:
    family = FakeFamily(MEMBERS)
    family.rows = {"Dates": [dates_row(TODAY + dt.timedelta(days=14), days="14")]}
    assert send_due_reminders(family, FakeMessenger(), MEMBERS, TODAY) == 3


def test_bad_dates_are_skipped() -> None:
    family = FakeFamily(MEMBERS)
    family.rows = {"Dates": [["x", "y", "renewal", "soon", "", "30,7,1", "confirmed"]]}
    assert send_due_reminders(family, FakeMessenger(), MEMBERS, TODAY) == 0


def test_cron_endpoint_needs_the_key() -> None:
    family = FakeFamily(MEMBERS)
    family.rows = {"Dates": []}
    services = Services(settings=make_settings(), messenger=FakeMessenger(), family=family)
    client = TestClient(create_app(services))
    assert client.post("/cron/reminders").status_code == 403
    assert client.post("/cron/reminders", headers={"x-cron-key": "nope"}).status_code == 403
    response = client.post("/cron/reminders", headers={"x-cron-key": ADMIN_KEY})
    assert response.status_code == 200
    assert response.json() == {"sent": 0, "copies_removed": 0, "papers_scanned": 0}


def test_cron_before_drive_is_connected_is_503() -> None:
    services = Services(
        settings=make_settings(), messenger=FakeMessenger(), family=FakeFamily(None)
    )
    client = TestClient(create_app(services))
    assert client.post("/cron/reminders", headers={"x-cron-key": ADMIN_KEY}).status_code == 503
