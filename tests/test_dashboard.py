import datetime as dt
import re

import pytest
from fastapi.testclient import TestClient

from app import dashboard
from app.intake import INDIA
from app.main import Services, create_app
from app.sheet import Member
from app.web_auth import COOKIE, Signer, is_dashboard_request, signing_key
from tests.conftest import (
    ADMIN_KEY,
    PAPA,
    FakeFamily,
    FakeMessenger,
    make_settings,
    signed,
    text_payload,
)

ANKIT = Member(name="Ankit", number="14155550100", role="admin", language="english")
TODAY = dt.datetime.now(INDIA).date()


def _in(days: int) -> str:
    return (TODAY + dt.timedelta(days=days)).isoformat()


@pytest.fixture
def family() -> FakeFamily:
    fam = FakeFamily({PAPA.number: PAPA, ANKIT.number: ANKIT})
    fam.rows = {
        "Documents": [
            [
                "2026-12-01",
                "Ramesh",
                "insurance",
                "Star Health <b>policy</b>",
                "https://drive.google.com/file/d/f1/view",
                "f1",
                "",
                "no",
                "",
                "",
                "Priya",
                "Renews soon, Rs 24,310.",
            ],
            [
                "2026-11-10",
                "Ramesh",
                "id",
                "PAN card",
                "https://drive.google.com/file/d/f2/view",
                "f2",
                "xxxx234F",
                "yes",
                "",
                "",
                "Ankit",
                "PAN ABCDE1234F of Ramesh.",
            ],
        ],
        "Dates": [
            ["Star Health <b>policy</b>", "Ramesh", "renewal", _in(9), "24310", "", "confirmed"],
            ["LIC", "Ramesh", "premium", _in(20), "", "", "pending"],
            ["Old FD", "Ramesh", "maturity", _in(-5), "", "", "confirmed"],
        ],
        "Facts": [
            ["2026-12-02", "Ramesh", "PAN", "ABCDE1234F", "yes", "Ankit"],
            ["2026-12-02", "Ramesh", "Blood group", "B+", "no", "Ankit"],
        ],
        "Log": [
            ["2026-12-08T09:00:00", "Ramesh Tyagi", "reminded", "Star Health", ""],
            ["2026-12-08T09:00:00", "Ankit", "reminded", "Star Health", ""],
            ["2026-12-08T20:30:00", "Priya", "added", "Star Health", "wamid.9"],
        ],
    }
    return fam


@pytest.fixture
def services(messenger: FakeMessenger, family: FakeFamily) -> Services:
    return Services(settings=make_settings(), messenger=messenger, family=family)


@pytest.fixture
def client(services: Services) -> TestClient:
    return TestClient(create_app(services), base_url="https://example.test")


def _signer() -> Signer:
    key = signing_key("", ADMIN_KEY)
    assert key is not None
    return Signer(key)


def _link_token(client: TestClient, messenger: FakeMessenger, number: str) -> str:
    body, headers = signed(text_payload(number, "Dashboard", f"wamid.{len(messenger.sent)}"))
    assert client.post("/webhook", content=body, headers=headers).status_code == 200
    match = re.search(r"/app/login\?t=(\S+)", messenger.sent[-1][1])
    assert match is not None
    return match.group(1)


def _signed_in(client: TestClient, messenger: FakeMessenger, number: str = ANKIT.number) -> None:
    token = _link_token(client, messenger, number)
    response = client.post("/app/login", data={"t": token}, follow_redirects=False)
    assert response.status_code == 303


@pytest.mark.parametrize("text", ["dashboard", " Dashboard! ", "website", "dashboard bhejo"])
def test_dashboard_words(text: str) -> None:
    assert is_dashboard_request(text)


@pytest.mark.parametrize("text", ["", "Papa ka PAN kya hai", "dashboard pe kya hai papa ka"])
def test_other_text_is_not_a_dashboard_request(text: str) -> None:
    assert not is_dashboard_request(text)


def test_bot_replies_with_a_sign_in_link(client: TestClient, messenger: FakeMessenger) -> None:
    _link_token(client, messenger, ANKIT.number)
    to, text = messenger.sent[-1]
    assert to == ANKIT.number
    assert "https://example.test/app/login?t=" in text
    assert "15 minutes" in text


def test_link_page_asks_for_a_tap_and_does_not_sign_in(
    client: TestClient, messenger: FakeMessenger
) -> None:
    token = _link_token(client, messenger, ANKIT.number)
    response = client.get("/app/login", params={"t": token})
    assert response.status_code == 200
    assert "Open the family dashboard" in response.text
    assert COOKIE not in response.cookies
    assert response.headers["cache-control"] == "no-store"


def test_sign_in_sets_a_cookie_logs_it_and_works_once(
    client: TestClient, messenger: FakeMessenger, family: FakeFamily
) -> None:
    token = _link_token(client, messenger, ANKIT.number)
    first = client.post("/app/login", data={"t": token}, follow_redirects=False)
    assert first.status_code == 303
    assert first.headers["location"] == "/app"
    cookie = first.headers["set-cookie"]
    assert "HttpOnly" in cookie and "Secure" in cookie and "Path=/app" in cookie
    assert family.rows["Log"][-1][1:4] == ["Ankit", "signed in", "dashboard"]

    again = TestClient(client.app, base_url="https://example.test")
    assert again.post("/app/login", data={"t": token}).status_code == 400
    assert again.get("/app/login", params={"t": token}).status_code == 400


def test_expired_or_tampered_links_are_refused(client: TestClient) -> None:
    expired = _signer().make("link", ANKIT.number, 60, now=0)
    assert client.post("/app/login", data={"t": expired}).status_code == 400
    good = _signer().make("link", ANKIT.number, 60)
    body, _, mac = good.partition(".")
    tampered = f"{body}x.{mac}"
    assert client.post("/app/login", data={"t": tampered}).status_code == 400
    # A session cookie can't be used as a link, and the other way round.
    session = _signer().make("session", ANKIT.number, 60)
    assert client.post("/app/login", data={"t": session}).status_code == 400


def test_pages_need_a_session(client: TestClient) -> None:
    for path in ("/app", "/app/parents", "/app/documents", "/app/dates", "/app/activity"):
        response = client.get(path)
        assert response.status_code == 401
        assert "Send <b>dashboard</b>" in response.text


def test_a_link_for_a_stranger_does_not_sign_in(client: TestClient) -> None:
    token = _signer().make("link", "15550009999", 60)
    assert client.post("/app/login", data={"t": token}).status_code == 403


def test_removing_a_member_signs_them_out(
    client: TestClient, messenger: FakeMessenger, family: FakeFamily
) -> None:
    _signed_in(client, messenger)
    assert client.get("/app").status_code == 200
    family._members = {PAPA.number: PAPA}
    assert client.get("/app").status_code == 401


def test_home_shows_upcoming_dates_and_escapes_sheet_text(
    client: TestClient, messenger: FakeMessenger
) -> None:
    _signed_in(client, messenger)
    page = client.get("/app").text
    assert "Hello, Ankit" in page
    assert "Star Health &lt;b&gt;policy&lt;/b&gt; renewal" in page
    assert "<b>policy</b>" not in page
    assert "in 9 days" in page
    assert "₹24,310" in page
    assert "Old FD" not in page  # already past
    assert "Reminder is off: LIC premium" in page


def test_documents_mask_sensitive_summaries_and_open_through_the_log(
    client: TestClient, messenger: FakeMessenger, family: FakeFamily
) -> None:
    _signed_in(client, messenger)
    page = client.get("/app/documents").text
    assert "ABCDE1234F" not in page
    assert "xxxx234F" in page
    assert "/app/open?f=f2" in page
    assert "drive.google.com/file/d/f2" not in page

    response = client.get("/app/open", params={"f": "f2"}, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "https://drive.google.com/file/d/f2/view"
    assert family.rows["Log"][-1][1:4] == ["Ankit", "link", "PAN card"]
    assert client.get("/app/open", params={"f": "nope"}).status_code == 404


def test_documents_search_and_filter(client: TestClient, messenger: FakeMessenger) -> None:
    _signed_in(client, messenger)
    page = client.get("/app/documents", params={"q": "pan"}).text
    assert "PAN card" in page and "Star Health" not in page
    page = client.get("/app/documents", params={"who": "Nobody"}).text
    assert "No papers match" in page


def test_parents_page_masks_id_facts(client: TestClient, messenger: FakeMessenger) -> None:
    _signed_in(client, messenger)
    page = client.get("/app/parents").text
    assert "Ramesh Tyagi" in page
    assert "ABCDE1234F" not in page
    assert "xxxx234F" in page
    assert "B+" in page
    assert "/app/open?tab=Facts" in page


def test_activity_shows_one_line_per_reminder(client: TestClient, messenger: FakeMessenger) -> None:
    _signed_in(client, messenger)
    page = client.get("/app/activity").text
    assert page.count("sent a reminder: Star Health") == 1
    assert "<b>Priya</b> filed Star Health" in page
    assert "<b>Ankit</b> signed in to the dashboard" in page


def test_dates_page_groups_by_month(client: TestClient, messenger: FakeMessenger) -> None:
    _signed_in(client, messenger)
    page = client.get("/app/dates").text
    assert (TODAY + dt.timedelta(days=9)).strftime("%B %Y") in page
    assert "Old FD" not in page


def test_parents_fall_back_to_people_with_papers() -> None:
    docs = dashboard.load_docs(FakeFamily(None))
    assert dashboard.parents({ANKIT.number: ANKIT}, docs) == []
    doc = dashboard.Doc("", "Sunita", "id", "Passport", "", "", False, "", "")
    assert dashboard.parents({ANKIT.number: ANKIT}, [doc]) == ["Sunita"]
