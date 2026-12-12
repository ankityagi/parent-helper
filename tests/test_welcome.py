"""The welcome message: once on a member's first message, and again on "hi" or "help"."""

import pytest
from fastapi.testclient import TestClient

from app import replies
from app.family import Welcomed
from app.main import Services, create_app
from tests.conftest import (
    PAPA,
    FakeFamily,
    FakeMessenger,
    document_payload,
    make_settings,
    signed,
    text_payload,
)
from tests.test_intake import ANKIT, LIC, MEMBERS, FakeExtractor


def make(family: FakeFamily | None = None) -> tuple[TestClient, FakeMessenger, FakeFamily]:
    messenger = FakeMessenger()
    family = family or FakeFamily(dict(MEMBERS))
    services = Services(
        settings=make_settings(),
        messenger=messenger,
        family=family,
        extractor=FakeExtractor(LIC),
    )
    return TestClient(create_app(services)), messenger, family


def post(client: TestClient, payload: dict[str, object]) -> None:
    body, headers = signed(payload)
    assert client.post("/webhook", content=body, headers=headers).status_code == 200


def test_first_message_gets_the_welcome_once_and_it_is_logged() -> None:
    client, messenger, family = make()
    post(client, text_payload(ANKIT.number, "hi", "wamid.1"))
    post(client, document_payload(ANKIT.number, "wamid.2"))
    welcomes = [text for _, text in messenger.sent if "Here's what I can do" in text]
    assert len(welcomes) == 1
    assert welcomes[0].startswith("Hi Ankit!")
    welcomed = [row[1] for row in family.rows["Log"] if row[2] == "welcomed"]
    assert welcomed == ["Ankit Tyagi"]


def test_welcome_covers_every_capability() -> None:
    text = replies.welcome("Ankit Tyagi", "english")
    for words in ("File papers", "Answer questions", "Remember things", "Reminders"):
        assert words in text
    assert "*dashboard*" in text and "*help*" in text
    assert "passwords, PINs or OTPs" in text
    assert len(text) < 1024  # short enough to read on a phone


@pytest.mark.parametrize("language", ["english", "hinglish", "hindi"])
def test_welcome_in_each_language_names_the_keywords(language: str) -> None:
    text = replies.welcome("Ramesh Tyagi", language)
    assert "Ramesh" in text and "Tyagi" not in text
    assert "dashboard" in text and "help" in text


def test_a_paper_sent_first_is_still_filed_after_the_welcome() -> None:
    client, messenger, family = make()
    post(client, document_payload(ANKIT.number))
    assert messenger.sent[0][1].startswith("Hi Ankit!")
    assert family.stored
    later = [text for _, text in messenger.sent[1:]] + [body for _, body, _ in messenger.buttons]
    assert any("File ho gaya" in text or "Filed:" in text for text in later)


@pytest.mark.parametrize("word", ["help", "Hi!", "  HELLO ", "menu", "namaste", "?", "मदद"])
def test_help_words_bring_the_welcome_back(word: str) -> None:
    family = FakeFamily(dict(MEMBERS))
    family.rows["Log"] = [["2026-12-01T10:00:00", "Ankit Tyagi", "welcomed", "", "wamid.0"]]
    client, messenger, _ = make(family)
    post(client, text_payload(ANKIT.number, word))
    assert len(messenger.sent) == 1
    assert "Here's what I can do" in messenger.sent[0][1]
    assert len(family.rows["Log"]) == 1  # no second "welcomed" row


def test_someone_welcomed_before_a_restart_is_not_welcomed_again() -> None:
    family = FakeFamily(dict(MEMBERS))
    family.rows["Log"] = [["2026-12-01T10:00:00", "papa  TYAGI", "welcomed", "", ""]]
    welcomed = Welcomed()
    assert welcomed.claim(family, "Papa Tyagi") is False
    assert welcomed.claim(family, PAPA.name) is True
    assert welcomed.claim(family, PAPA.name) is False


@pytest.mark.parametrize("text", ["hi there, when is the LIC due?", "help me find the PAN"])
def test_sentences_are_not_help_requests(text: str) -> None:
    assert not replies.is_help_request(text)
