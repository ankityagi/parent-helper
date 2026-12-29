"""Questions, document requests and reminder buttons from family members."""

import datetime as dt
from typing import Any

from fastapi.testclient import TestClient

from app.answer import IndexedDoc, IndexedFact, NewFact, Route
from app.main import Services, create_app
from tests.conftest import (
    PAPA,
    FakeFamily,
    FakeMessenger,
    already_welcomed,
    make_settings,
    signed,
    text_payload,
)

LIC_ROW = [
    "2026-12-05",
    "Ramesh Tyagi",
    "insurance",
    "LIC Jeevan Anand",
    "https://drive.google.com/file/d/f-lic/view",
    "f-lic",
    "xxxx6789",
    "no",
    "no",
    "confirmed",
    "Ankit Tyagi",
    "Sum assured 5 lakh. Nominee Sunita.",
]
PAN_ROW = [
    "2026-12-05",
    "Ramesh Tyagi",
    "id",
    "PAN card",
    "https://drive.google.com/file/d/f-pan/view",
    "f-pan",
    "xxxx234F",
    "yes",
    "no",
    "confirmed",
    "Ankit Tyagi",
    "",
]
LIC_DATE = [
    "LIC Jeevan Anand",
    "Ramesh Tyagi",
    "maturity",
    "2031-03-28",
    "500000",
    "30,7,1",
    "confirmed",
]


class FakeAnswerer:
    def __init__(self, route: Route, file_answer: str = "") -> None:
        self.route_result = route
        self.file_answer = file_answer
        self.seen_docs: list[IndexedDoc] = []
        self.seen_facts: list[IndexedFact] = []
        self.seen_people: list[str] = []
        self.questions: list[str] = []
        self.file_reads: list[tuple[str, bytes]] = []

    def route(
        self,
        question: str,
        asker: str,
        language: str,
        docs: list[IndexedDoc],
        facts: list[IndexedFact],
        people: list[str],
        today: dt.date,
    ) -> Route:
        self.questions.append(question)
        self.seen_docs = docs
        self.seen_facts = facts
        self.seen_people = people
        return self.route_result

    def read_and_answer(
        self, question: str, language: str, doc: IndexedDoc, data: bytes, mime: str
    ) -> str:
        self.file_reads.append((doc.file_id, data))
        return self.file_answer


def setup(
    route: Route, file_answer: str = ""
) -> tuple[TestClient, FakeMessenger, FakeFamily, FakeAnswerer]:
    messenger = FakeMessenger()
    family = FakeFamily({PAPA.number: PAPA})
    family.rows = {"Documents": [LIC_ROW, PAN_ROW], "Dates": [LIC_DATE]}
    answerer = FakeAnswerer(route, file_answer)
    services = Services(
        settings=make_settings(),
        messenger=messenger,
        family=family,
        answerer=answerer,
        welcomed=already_welcomed(family),
    )
    return TestClient(create_app(services)), messenger, family, answerer


def post(client: TestClient, payload: dict[str, Any]) -> None:
    body, headers = signed(payload)
    assert client.post("/webhook", content=body, headers=headers).status_code == 200


def test_question_is_answered_from_the_index() -> None:
    route = Route(intent="answer", refs=[1], needs_file=False, reply="28 Mar 2031 ko, 5 lakh.")
    client, messenger, family, answerer = setup(route)
    post(client, text_payload(PAPA.number, "Meri LIC kab mature hogi?"))
    assert messenger.sent == [(PAPA.number, "28 Mar 2031 ko, 5 lakh.")]
    lic = answerer.seen_docs[0]
    assert lic.summary == "Sum assured 5 lakh. Nominee Sunita."
    assert lic.dates == ("maturity 2031-03-28 (Rs 500000) [reminder on]",)
    assert answerer.seen_docs[1].sensitive is True
    assert family.reads == []


def test_detail_question_rereads_the_file_from_drive() -> None:
    route = Route(intent="answer", refs=[1], needs_file=True, reply="")
    client, messenger, family, answerer = setup(route, "Suicide in year 1 isn't covered.")
    post(client, text_payload(PAPA.number, "What does the LIC not cover?"))
    assert family.reads == ["f-lic"]
    assert answerer.file_reads == [("f-lic", b"%PDF stored")]
    assert messenger.sent == [(PAPA.number, "Suicide in year 1 isn't covered.")]
    assert family.rows["Log"][0][2:4] == ["read", "LIC Jeevan Anand"]


def test_send_request_sends_the_file() -> None:
    route = Route(intent="send", refs=[1], needs_file=False, reply="")
    client, messenger, family, _ = setup(route)
    post(client, text_payload(PAPA.number, "Mera LIC bhejo"))
    assert messenger.documents == [
        (PAPA.number, b"%PDF stored", "application/pdf", "2026-12-05 LIC.pdf")
    ]
    assert family.rows["Log"][0][2] == "sent"


def test_sensitive_documents_go_as_a_link_only() -> None:
    route = Route(intent="send", refs=[2], needs_file=False, reply="")
    client, messenger, family, _ = setup(route)
    post(client, text_payload(PAPA.number, "PAN card bhejo"))
    assert messenger.documents == []
    assert family.reads == []
    assert "https://drive.google.com/file/d/f-pan/view" in messenger.sent[0][1]
    assert family.rows["Log"][0][2] == "link"


def test_send_with_no_match_says_so() -> None:
    route = Route(intent="send", refs=[42], needs_file=False, reply="")
    client, messenger, _, _ = setup(route)
    post(client, text_payload(PAPA.number, "Passport bhejo"))
    assert "nahi mila" in messenger.sent[0][1]


def button_payload(button_id: str) -> dict[str, Any]:
    payload = text_payload(PAPA.number, "", "wamid.btn")
    msg = payload["entry"][0]["changes"][0]["value"]["messages"][0]
    msg.pop("text")
    msg["type"] = "interactive"
    msg["interactive"] = {
        "type": "button_reply",
        "button_reply": {"id": button_id, "title": "Haan"},
    }
    return payload


def test_yes_button_turns_reminders_on() -> None:
    client, messenger, family, answerer = setup(Route(intent="other", needs_file=False, reply=""))
    post(client, button_payload("remind:yes:Dates!G5:G6"))
    assert family.cell_writes == [("Dates!G5:G6", "confirmed")]
    assert "yaad dila dunga" in messenger.sent[0][1]
    assert answerer.questions == []


def test_no_button_turns_reminders_off() -> None:
    client, messenger, family, _ = setup(Route(intent="other", needs_file=False, reply=""))
    post(client, button_payload("remind:no:Dates!G5:G6"))
    assert family.cell_writes == [("Dates!G5:G6", "pending")]
    assert "reminder nahi" in messenger.sent[0][1]


def test_a_forged_button_cannot_write_elsewhere() -> None:
    client, messenger, family, _ = setup(Route(intent="other", needs_file=False, reply=""))
    post(client, button_payload("remind:yes:Members!B2:B2"))
    assert family.cell_writes == []
    assert messenger.sent == []


PAN_FACT = ["2026-12-09", "Ramesh Tyagi", "PAN number", "ABCDE1234F", "yes", "Ankit Tyagi"]
DOCTOR_FACT = [
    "2026-12-09",
    "Ramesh Tyagi",
    "Family doctor",
    "Dr Mehta, 98100 12345",
    "no",
    "Ankit Tyagi",
]


def remember(*facts: NewFact) -> Route:
    return Route(intent="remember", needs_file=False, reply="", facts=list(facts))


def test_a_stated_fact_is_saved_for_the_family() -> None:
    fact = NewFact(
        person="Ramesh Tyagi", topic="Family doctor", value="Dr Mehta, 98100 12345", sensitive=False
    )
    client, messenger, family, answerer = setup(remember(fact))
    post(client, text_payload(PAPA.number, "Hamare doctor Dr Mehta hain, 98100 12345"))
    assert family.rows["Facts"][0][1:] == [*DOCTOR_FACT[1:5], PAPA.name]
    assert "Dr Mehta, 98100 12345" in messenger.sent[0][1]
    assert family.rows["Log"][0][2:4] == ["saved", "Family doctor"]
    assert answerer.seen_people == [PAPA.name]


def test_an_id_number_is_saved_whole_but_masked_in_the_reply() -> None:
    # The model forgot the flag: the code still sees a PAN and marks it sensitive.
    fact = NewFact(person="Ramesh Tyagi", topic="PAN", value="ABCDE1234F", sensitive=False)
    client, messenger, family, _ = setup(remember(fact))
    post(client, text_payload(PAPA.number, "Papa ka PAN ABCDE1234F hai"))
    assert family.rows["Facts"][0][3:5] == ["ABCDE1234F", "yes"]
    assert "ABCDE1234F" not in messenger.sent[0][1]
    assert "xxxx234F" in messenger.sent[0][1]


def test_passwords_and_pins_are_never_saved() -> None:
    fact = NewFact(person="Ramesh Tyagi", topic="ATM PIN", value="4321", sensitive=True)
    client, messenger, family, _ = setup(remember(fact))
    post(client, text_payload(PAPA.number, "Papa ka ATM PIN 4321 hai"))
    assert "Facts" not in family.rows
    assert "PIN" in messenger.sent[0][1]


def test_another_member_gets_saved_facts_with_ids_masked() -> None:
    route = Route(intent="answer", needs_file=False, reply="PAN xxxx234F hai.", fact_refs=[1])
    client, messenger, family, answerer = setup(route)
    family.rows["Facts"] = [PAN_FACT, DOCTOR_FACT]
    post(client, text_payload(PAPA.number, "Papa ka PAN kya hai?"))
    assert [fact.value for fact in answerer.seen_facts] == ["xxxx234F", "Dr Mehta, 98100 12345"]
    reply = messenger.sent[0][1]
    assert reply.startswith("PAN xxxx234F hai.")
    assert "https://sheet.example/facts" in reply
    assert "ABCDE1234F" not in reply
    assert family.rows["Log"][0][2:4] == ["link", "PAN number"]


def test_plain_facts_are_answered_without_a_link() -> None:
    route = Route(intent="answer", needs_file=False, reply="Dr Mehta, 98100 12345.", fact_refs=[2])
    client, messenger, family, _ = setup(route)
    family.rows["Facts"] = [PAN_FACT, DOCTOR_FACT]
    post(client, text_payload(PAPA.number, "Doctor ka number?"))
    assert messenger.sent == [(PAPA.number, "Dr Mehta, 98100 12345.")]
    assert "Log" not in family.rows


def test_remember_with_nothing_to_keep_asks_instead_of_failing() -> None:
    client, messenger, family, _ = setup(remember())
    post(client, text_payload(PAPA.number, "yaad rakhna"))
    assert "Facts" not in family.rows
    assert "save" in messenger.sent[0][1]
    assert "Maaf" not in messenger.sent[0][1]


def test_a_multi_line_address_is_saved_whole() -> None:
    address = "Flat 12, Shanti Apartments, Sector 15, Noida 201301"
    fact = NewFact(person="Family", topic="Home address", value=address, sensitive=False)
    client, messenger, family, _ = setup(remember(fact))
    post(client, text_payload(PAPA.number, "Ghar ka address:\nFlat 12, Shanti Apartments\nNoida"))
    assert family.rows["Facts"][0][1:5] == ["Family", "Home address", address, "no"]
    assert address in messenger.sent[0][1]
