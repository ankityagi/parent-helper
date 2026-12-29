"""Which dates get a reminder, when, and the scan of papers filed earlier."""

import dataclasses
import datetime as dt

import pytest

from app import replies
from app.dashboard import home, load_index
from app.llm import DateKind, DueDate, Extraction, settle_date_order, unreadable
from app.notify import send_due_reminders
from app.reminders import days_ahead, days_cell, next_date, same_birthday
from app.scan import scan_filed_papers
from app.whatsapp import Media, SendError
from tests.conftest import PAPA, FakeExtractor, FakeFamily, FakeMessenger, document_payload
from tests.test_intake import ANKIT, LIC, MEMBERS, make_client, post

TODAY = dt.date(2026, 12, 28)
BORN = dt.date(1955, 12, 30)


def due(kind: DateKind, on: dt.date, worth: bool = True) -> DueDate:
    return DueDate(kind=kind, due_on=on, worth_reminding=worth)


def paper(*dates: DueDate, title: str = "Passport", person: str = "Ramesh") -> Extraction:
    return LIC.model_copy(update={"title": title, "person": person, "dates": list(dates)})


def birthday_row(person: str = PAPA.name, on: str = "1955-12-30") -> list[str]:
    return ["Aadhaar", person, "birthday", on, "", "2,0", "confirmed"]


def test_passport_gets_six_months_and_a_birthday_gets_two_days() -> None:
    passport = paper(due("birthday", BORN), due("expiry", dt.date(2031, 3, 28), worth=False))
    client, messenger, family, _ = make_client(passport)
    post(client, document_payload(ANKIT.number))
    assert [row[2:] for row in family.rows["Dates"]] == [
        ["expiry", "2031-03-28", "", "180,90,30,7", "confirmed"],
        ["birthday", "1955-12-30", "", "2,0", "confirmed"],
    ]
    [(_, receipt, buttons)] = messenger.buttons
    assert "expiry 28 Mar 2031 (6 months, 3 months, 30 days and 7 days before)" in receipt
    assert "birthday 30 Dec (2 days before and on the day)" in receipt
    assert "1955" not in receipt
    assert buttons == [("remind:no:Dates!G2:G3", "Turn off")]


def test_a_date_not_worth_it_is_noted_and_offered() -> None:
    client, messenger, family, _ = make_client(paper(due("other", dt.date(2031, 1, 1), False)))
    post(client, document_payload(ANKIT.number))
    assert family.rows["Dates"][0][6] == "pending"
    [(_, receipt, buttons)] = messenger.buttons
    assert "Dates noted: other 01 Jan 2031." in receipt
    assert [button for button, _ in buttons] == ["remind:yes:Dates!G2:G2", "remind:no:Dates!G2:G2"]


def test_turn_off_covers_only_the_reminders_that_are_on() -> None:
    mixed = paper(due("other", dt.date(2031, 1, 1), False), due("premium", dt.date(2031, 2, 1)))
    client, messenger, family, _ = make_client(mixed)
    post(client, document_payload(ANKIT.number))
    assert [row[2] for row in family.rows["Dates"]] == ["premium", "other"]
    assert messenger.buttons[0][2][0][0] == "remind:no:Dates!G2:G2"


def test_a_blurry_date_is_never_switched_on_by_itself() -> None:
    blurry = paper(due("expiry", dt.date(2031, 3, 28))).model_copy(update={"confidence": "low"})
    client, messenger, family, _ = make_client(blurry)
    post(client, document_payload(ANKIT.number))
    assert family.rows["Dates"][0][6] == "pending"
    assert len(messenger.buttons[0][2]) == 2


@pytest.mark.parametrize("status", ["confirmed", "pending"])
def test_a_second_id_card_does_not_add_the_birthday_again(status: str) -> None:
    family = FakeFamily(dict(MEMBERS))
    family.rows["Dates"] = [[*birthday_row()[:6], status]]
    client, messenger, _, _ = make_client(paper(due("birthday", BORN)), family=family)
    post(client, document_payload(ANKIT.number))
    assert len(family.rows["Dates"]) == 1
    assert messenger.buttons == []


def test_no_birthday_for_a_paper_without_a_person() -> None:
    client, _, family, _ = make_client(paper(due("birthday", BORN), person="unknown"))
    post(client, document_payload(ANKIT.number))
    assert not family.rows.get("Dates")


def test_same_birthday() -> None:
    assert same_birthday("Ramesh Tyagi", "1955-12-30", "ramesh tyagi", "1956-01-01")
    assert same_birthday("Ramesh", "1955-12-30", "Ramesh Tyagi", "1954-12-30")
    assert not same_birthday("Ramesh Kumar", "1955-12-30", "Ramesh Tyagi", "1960-05-01")


@pytest.mark.parametrize(
    ("on", "today", "expected"),
    [
        (BORN, TODAY, dt.date(2026, 12, 30)),
        (BORN, dt.date(2026, 12, 30), dt.date(2026, 12, 30)),
        (BORN, dt.date(2026, 12, 31), dt.date(2027, 12, 30)),
        (dt.date(1960, 2, 29), dt.date(2027, 1, 1), dt.date(2027, 2, 28)),
        (dt.date(1960, 2, 29), dt.date(2028, 1, 1), dt.date(2028, 2, 29)),
    ],
)
def test_birthdays_come_round_every_year(on: dt.date, today: dt.date, expected: dt.date) -> None:
    assert next_date("birthday", on, today) == expected
    assert next_date("expiry", on, today) == on


@pytest.mark.parametrize(
    ("today", "when"),
    [
        (TODAY, "in 2 days, on 30 Dec"),
        (dt.date(2026, 12, 29), None),
        (dt.date(2026, 12, 30), "today"),
        (dt.date(2027, 12, 28), "in 2 days, on 30 Dec"),
    ],
)
def test_birthday_reminders_skip_the_person_and_repeat(today: dt.date, when: str | None) -> None:
    family, messenger = FakeFamily(dict(MEMBERS)), FakeMessenger()
    family.rows["Dates"] = [birthday_row(), birthday_row("Ramesh")]  # two papers, one message
    send_due_reminders(family, messenger, MEMBERS, today)
    expected = [(ANKIT.number, "birthday_reminder", "en", ["Ramesh", when])] if when else []
    assert messenger.templates == expected


class NotApprovedYet(FakeMessenger):
    def send_template(self, to: str, name: str, language: str, params: list[str]) -> None:
        if name == "birthday_reminder":
            raise SendError(404, 132001)
        super().send_template(to, name, language, params)


def test_birthdays_use_the_old_template_until_the_new_one_is_approved() -> None:
    family, messenger = FakeFamily(dict(MEMBERS)), NotApprovedYet()
    family.rows["Dates"] = [birthday_row()]
    assert send_due_reminders(family, messenger, MEMBERS, TODAY) == 1
    [(_, name, _, params)] = messenger.templates
    assert (name, params) == (
        "doc_reminder_v2",
        ["birthday reminder", "Ramesh", "30 Dec 2026", "2"],
    )


def test_expiry_reminder_goes_out_180_days_before() -> None:
    family, messenger = FakeFamily(dict(MEMBERS)), FakeMessenger()
    on = TODAY + dt.timedelta(days=180)
    row = ["Passport", PAPA.name, "expiry", on.isoformat(), "", "180,90,30,7", "confirmed"]
    family.rows["Dates"] = [row]
    assert send_due_reminders(family, messenger, MEMBERS, TODAY) == 2
    assert messenger.templates[0][3][0] == "Passport expiry"


def test_dashboard_shows_the_next_birthday() -> None:
    family = FakeFamily(dict(MEMBERS))
    family.rows["Dates"] = [birthday_row()]
    page = home(load_index(family, ("Dates",), TODAY), ANKIT, TODAY)
    assert "Ramesh&#x27;s birthday" in page and "in 2 days" in page
    assert "1955" not in page


@pytest.mark.parametrize(
    ("language", "expected"),
    [
        ("english", "2 days before and on the day"),
        ("hinglish", "2 din pehle aur usi din"),
        ("hindi", "2 दिन पहले और उसी दिन"),
    ],
)
def test_when_reminded(language: str, expected: str) -> None:
    assert replies.when_reminded((2, 0), language) == expected


# ---- papers filed earlier ------------------------------------------------------------


def old_vault(*dates: list[str], papers: int = 1) -> FakeFamily:
    """Papers filed before the bot marked files as read."""
    family = FakeFamily(dict(MEMBERS))
    for n in range(papers):
        file_id, _ = family.store_file(PAPA.name, "Passport", "image/jpeg", bytes([n]))
        family.append_rows(
            "Documents", [["2026-12-01", PAPA.name, "id", "Passport", "https://x", file_id]]
        )
    family.files = [dataclasses.replace(file, dates_read=False) for file in family.files]
    family.rows["Dates"] = list(dates)
    return family


PASSPORT = paper(due("expiry", dt.date(2029, 2, 24)), due("birthday", BORN), title="Another name")


def test_scan_adds_dates_under_the_filed_title_and_reads_each_paper_once() -> None:
    family, extractor = old_vault(), FakeExtractor(PASSPORT)
    first = scan_filed_papers(family, extractor, MEMBERS, TODAY)
    assert (first.read, first.left) == (1, 0)
    assert [(row[0], row[2], row[6]) for row in family.rows["Dates"]] == [
        ("Passport", "expiry", "confirmed"),
        ("Passport", "birthday", "confirmed"),
    ]
    assert scan_filed_papers(family, extractor, MEMBERS, TODAY).read == 0
    assert len(extractor.calls) == 1


def test_scan_updates_a_date_it_already_has() -> None:
    known = ["Passport", PAPA.name, "renewal", "2029-02-24", "", "30,7,1", "pending"]
    family = old_vault(known, birthday_row())
    scan_filed_papers(family, FakeExtractor(PASSPORT), MEMBERS, TODAY)
    assert len(family.rows["Dates"]) == 2
    assert family.cell_writes == [
        ("Dates!C2:C2", "expiry"),
        ("Dates!F2:F2", "180,90,30,7"),
        ("Dates!G2:G2", "confirmed"),
    ]


def test_scan_respects_done_and_days_chosen_in_the_sheet() -> None:
    done = ["Passport", PAPA.name, "expiry", "2029-02-24", "", "30,7,1", "done"]
    custom = ["Passport", PAPA.name, "expiry", "2029-02-24", "", "45", "confirmed"]
    family = old_vault(done, custom, birthday_row())
    scan_filed_papers(family, FakeExtractor(PASSPORT), MEMBERS, TODAY)
    assert family.cell_writes == []


def test_scan_tries_again_later_when_the_model_gives_no_answer() -> None:
    family = old_vault(papers=2)
    result = scan_filed_papers(family, FakeExtractor(unreadable("x")), MEMBERS, TODAY)
    assert (result.read, result.left) == (0, 2)
    assert not any(file.dates_read for file in family.files)


def test_extraction_schema_makes_the_model_judge_every_date() -> None:
    from anthropic.lib._parse._transform import transform_schema

    schema = transform_schema(Extraction)
    assert "dates" in schema["required"]
    assert "worth_reminding" in schema["$defs"]["DueDate"]["required"]


# ---- what the first dry run on real papers found ------------------------------------


@pytest.mark.parametrize(
    ("country", "printed", "expected"),
    [
        ("usa", "01/04/2027", dt.date(2027, 1, 4)),
        ("india", "01/04/2027", dt.date(2027, 4, 1)),
        ("india", "04/23/2027", dt.date(2030, 1, 1)),  # can't be day first: keep the model's
        ("other", "01/04/2027", dt.date(2030, 1, 1)),
        ("usa", "24 Feb 2029", dt.date(2030, 1, 1)),
    ],
)
def test_the_country_decides_the_date_order(country: str, printed: str, expected: dt.date) -> None:
    date = due("expiry", dt.date(2030, 1, 1)).model_copy(update={"printed": printed})
    result = settle_date_order(paper(date).model_copy(update={"country": country}))
    assert result.dates[0].due_on == expected


@pytest.mark.parametrize(
    ("kind", "left", "cell", "ahead"),
    [
        ("expiry", 400, "180,90,30,7", (180, 90, 30, 7)),
        ("expiry", 20, "180,90,30,7", (7,)),
        ("expiry", 7, "180,90,30,7,6,0", (6, 0)),
        ("premium", 1, "30,7,1,0", (0,)),
        ("expiry", 0, "180,90,30,7,0", (0,)),
        ("birthday", -9000, "2,0", (2, 0)),
    ],
)
def test_a_late_find_is_still_reminded(
    kind: str, left: int, cell: str, ahead: tuple[int, ...]
) -> None:
    assert days_cell(kind, left) == cell
    assert days_ahead(kind, left) == ahead


def test_a_paper_expiring_next_week_reminds_tomorrow_and_on_the_day() -> None:
    family, messenger = FakeFamily(dict(MEMBERS)), FakeMessenger()
    days = days_cell("expiry", 7)
    on = TODAY + dt.timedelta(days=7)
    family.rows["Dates"] = [["Licence", "Esha", "expiry", on.isoformat(), "", days, "confirmed"]]
    sent = [
        send_due_reminders(family, messenger, MEMBERS, TODAY + dt.timedelta(days=n))
        for n in range(1, 9)
    ]
    assert sent == [2, 0, 0, 0, 0, 0, 2, 0]


def test_papers_of_someone_not_on_the_list_share_one_name() -> None:
    client, messenger, family, extractor = make_client(
        paper(due("birthday", BORN), person="Asha K")
    )
    post(client, document_payload(ANKIT.number, "wamid.1"))
    messenger.media = Media(data=b"another card", mime_type="image/jpeg")
    extractor.result = paper(due("birthday", BORN), person="Asha K Tyagi")
    post(client, document_payload(ANKIT.number, "wamid.2"))
    assert [row[1] for row in family.rows["Documents"]] == ["Asha K", "Asha K"]
    assert "Asha K" in extractor.calls[1]["people"]
    assert len(family.rows["Dates"]) == 1


class WritesCells(FakeFamily):
    def set_cells(self, a1_range: str, value: str) -> None:
        super().set_cells(a1_range, value)
        tab, _, cells = a1_range.partition("!")
        first = cells.partition(":")[0]
        self.rows[tab][int(first[1:]) - 2][ord(first[0]) - ord("A")] = value


def test_scan_names_the_owner_and_corrects_a_swapped_date() -> None:
    row = ["Passport", "Family", "renewal", "2027-04-01", "", "30,7,1", "pending"]
    family = WritesCells(dict(MEMBERS))
    old = old_vault(row)
    family.files, family.rows = old.files, old.rows
    family.rows["Documents"][0][1] = "Family"
    licence = paper(due("expiry", dt.date(2027, 1, 4)), due("birthday", BORN), person="Asha K")
    scan_filed_papers(family, FakeExtractor(licence), MEMBERS, TODAY)
    assert family.rows["Documents"][0][1] == "Asha K"
    assert family.rows["Dates"] == [
        ["Passport", "Asha K", "expiry", "2027-01-04", "", "180,90,30,7,6,0", "confirmed"],
        ["Passport", "Asha K", "birthday", "1955-12-30", "", "2,0", "confirmed"],
    ]


def test_scan_keeps_both_dates_when_the_paper_has_both() -> None:
    row = ["Passport", PAPA.name, "premium", "2027-04-01", "", "30,7,1", "confirmed"]
    family = old_vault(row, birthday_row())
    both = paper(due("premium", dt.date(2027, 1, 4)), due("premium", dt.date(2027, 4, 1)))
    scan_filed_papers(family, FakeExtractor(both), MEMBERS, TODAY)
    assert family.cell_writes == []
    assert sorted(cells[3] for cells in family.rows["Dates"]) == [
        "1955-12-30",
        "2027-01-04",
        "2027-04-01",
    ]
