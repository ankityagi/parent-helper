import datetime as dt
from types import SimpleNamespace
from typing import Any

from app.llm import ClaudeExtractor, Extraction


class FakeMessages:
    def __init__(self, parsed: Extraction | None, stop_reason: str = "end_turn") -> None:
        self.kwargs: dict[str, Any] = {}
        self._response = SimpleNamespace(parsed_output=parsed, stop_reason=stop_reason)

    def parse(self, **kwargs: Any) -> Any:
        self.kwargs = kwargs
        return self._response


GOOD = Extraction(
    person="Ramesh", category="pension", title="Pension PPO", sensitive=False, confidence="high"
)


def extractor(messages: FakeMessages) -> ClaudeExtractor:
    return ClaudeExtractor("key", "claude-haiku-5-5", client=SimpleNamespace(messages=messages))  # type: ignore[arg-type]


def test_pdf_goes_as_a_document_block_with_context() -> None:
    messages = FakeMessages(GOOD)
    result = extractor(messages).extract(
        b"%PDF", "application/pdf", ["Ramesh Tyagi"], "ppo", "ppo.pdf", dt.date(2026, 12, 5)
    )
    assert result == GOOD
    assert messages.kwargs["model"] == "claude-haiku-5-5"
    assert messages.kwargs["output_format"] is Extraction
    [user] = messages.kwargs["messages"]
    doc, text = user["content"]
    assert doc["type"] == "document"
    assert doc["source"]["media_type"] == "application/pdf"
    assert "Today's date: 2026-12-05" in text["text"]
    assert "Family names: Ramesh Tyagi" in text["text"]


def test_images_go_as_image_blocks() -> None:
    messages = FakeMessages(GOOD)
    extractor(messages).extract(b"jpg", "image/jpeg", [], None, None, dt.date(2026, 12, 5))
    assert messages.kwargs["messages"][0]["content"][0]["type"] == "image"


def test_unreadable_formats_send_only_the_name_and_caption() -> None:
    messages = FakeMessages(GOOD)
    extractor(messages).extract(
        b"PK..", "application/msword", [], "will", "will.doc", dt.date(2026, 12, 5)
    )
    [only] = messages.kwargs["messages"][0]["content"]
    assert only["type"] == "text"
    assert "can't be shown" in only["text"]


def test_refusal_or_cutoff_files_it_as_low_confidence() -> None:
    result = extractor(FakeMessages(None, "refusal")).extract(
        b"%PDF", "application/pdf", [], None, "scan.pdf", dt.date(2026, 12, 5)
    )
    assert result.confidence == "low"
    assert result.title == "scan.pdf"
    assert result.person == "unknown"


def test_route_sends_the_index_and_question_as_data() -> None:
    from app.answer import ClaudeAnswerer, IndexedDoc, IndexedFact, Route

    route = Route(intent="answer", refs=[1], needs_file=False, reply="ok")
    messages = FakeMessages(route)  # type: ignore[arg-type]
    answerer = ClaudeAnswerer("k", "claude-haiku-5-5", client=SimpleNamespace(messages=messages))  # type: ignore[arg-type]
    doc = IndexedDoc(
        1,
        "Ramesh",
        "insurance",
        "LIC",
        "2026-12-05",
        "f",
        "l",
        False,
        "Sum 5 lakh",
        ("maturity 2031-03-28",),
    )
    fact = IndexedFact(1, "Ramesh", "PAN number", "xxxx234F", True, "2026-12-09", "Ankit")
    people = ["Ramesh", "Ankit"]
    result = answerer.route(
        "kab?", "Ramesh", "hinglish", [doc], [fact], people, dt.date(2026, 12, 6)
    )
    assert result == route
    text = messages.kwargs["messages"][0]["content"]
    assert "fact 1: PAN number | person: Ramesh | value: xxxx234F" in text
    assert "Family members: Ramesh, Ankit" in text
    assert "ref 1: LIC | person: Ramesh" in text
    assert "summary: Sum 5 lakh" in text
    assert "Reply in: Hinglish" in text
    assert text.endswith("Question:\nkab?")


def test_route_schema_makes_the_model_fill_facts() -> None:
    from anthropic.lib._parse._transform import transform_schema

    from app.answer import Route

    schema = transform_schema(Route)
    assert set(schema["required"]) == set(schema["properties"])
    assert "facts" in schema["required"]
    fact_schema = schema["$defs"]["NewFact"]
    assert set(fact_schema["required"]) == set(fact_schema["properties"])
