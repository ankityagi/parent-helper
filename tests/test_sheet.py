from app.sheet import DROPDOWNS, TABS, build_setup_requests, normalize_number, parse_members


def test_setup_creates_every_tab_with_headers() -> None:
    requests = build_setup_requests(first_sheet_id=0)
    titles = [
        r.get("updateSheetProperties", r.get("addSheet", {})).get("properties", {}).get("title")
        for r in requests
        if "updateSheetProperties" in r or "addSheet" in r
    ]
    assert titles == list(TABS)
    header_rows = [r["updateCells"] for r in requests if "updateCells" in r]
    first = [c["userEnteredValue"]["stringValue"] for c in header_rows[0]["rows"][0]["values"]]
    assert first == TABS["Documents"]


def test_every_dropdown_points_at_a_real_column() -> None:
    requests = build_setup_requests(first_sheet_id=0)
    validations = [r["setDataValidation"] for r in requests if "setDataValidation" in r]
    assert len(validations) == len(DROPDOWNS)
    for (tab, header), rule in zip(DROPDOWNS, validations, strict=True):
        assert rule["range"]["startColumnIndex"] == TABS[tab].index(header)


def test_phone_numbers_are_normalized() -> None:
    assert normalize_number("+91 98765-43210") == "919876543210"
    assert normalize_number("0091 98765 43210") == "919876543210"


def test_members_are_parsed_and_bad_rows_skipped() -> None:
    rows = [
        ["Ramesh Tyagi", "+91 98000 00001", "Parent", "Hinglish"],
        ["Ankit", "+1 (415) 555-0100"],
        ["", "+91 98000 00002", "parent"],
        ["No number"],
    ]
    members = parse_members(rows)
    assert set(members) == {"919800000001", "14155550100"}
    assert members["919800000001"].role == "parent"
    assert members["919800000001"].language == "hinglish"
    assert members["14155550100"].role == "sibling"


def test_append_rows_uses_raw_input_so_formulas_stay_text() -> None:
    from unittest.mock import MagicMock

    from app.sheet import append_rows

    sheets = MagicMock()
    append_rows(sheets, "sheet-1", "Documents", [['=HYPERLINK("x")']])
    kwargs = sheets.spreadsheets().values().append.call_args.kwargs
    assert kwargs["valueInputOption"] == "RAW"
    assert kwargs["range"] == "Documents!A1"


def test_file_state_store_round_trip(tmp_path: object) -> None:
    from pathlib import Path

    from app.state import FileStateStore, VaultState

    path = Path(str(tmp_path)) / "state.json"
    store = FileStateStore(str(path))
    assert store.load() is None
    store.save(VaultState(refresh_token="rt", folder_id="f", sheet_id="s"))
    assert FileStateStore(str(path)).load() == VaultState(
        refresh_token="rt", folder_id="f", sheet_id="s"
    )
    assert oct(path.stat().st_mode)[-3:] == "600"


def test_numbers_the_sheet_turned_into_floats_still_match() -> None:
    from app.sheet import parse_members

    members = parse_members([["Ankit", 14155550100.0, "admin", "english"]])
    assert "14155550100" in members


def test_member_typed_without_country_code_is_found() -> None:
    from app.sheet import find_member, parse_members

    members = parse_members([["Papa", "98765 43210", "parent", "hinglish"]])
    assert find_member(members, "919876543210") is not None
    assert find_member(members, "919876543211") is None


def test_members_number_column_is_plain_text() -> None:
    from app.sheet import build_setup_requests

    formats = [r for r in build_setup_requests(0) if "repeatCell" in r]
    assert formats[0]["repeatCell"]["cell"]["userEnteredFormat"]["numberFormat"]["type"] == "TEXT"


def test_members_are_read_unformatted() -> None:
    from unittest.mock import MagicMock

    from app.sheet import read_members

    sheets = MagicMock()
    sheets.spreadsheets().values().get().execute.return_value = {
        "values": [["Ankit", 919876543210, "admin", "english"]]
    }
    assert "919876543210" in read_members(sheets, "s")
    assert sheets.spreadsheets().values().get.call_args.kwargs["valueRenderOption"] == (
        "UNFORMATTED_VALUE"
    )


def test_status_range_points_at_the_status_column() -> None:
    from app.sheet import status_range

    assert status_range("Dates", "Dates!A5:G6") == "Dates!G5:G6"
    assert status_range("Dates", "'Dates'!A9:G9") == "Dates!G9:G9"


def test_set_cells_writes_one_value_per_row() -> None:
    from unittest.mock import MagicMock

    from app.sheet import set_cells

    sheets = MagicMock()
    set_cells(sheets, "s", "Dates!G5:G7", "confirmed")
    body = sheets.spreadsheets().values().update.call_args.kwargs["body"]
    assert body == {"values": [["confirmed"], ["confirmed"], ["confirmed"]]}


def test_documents_tab_has_a_summary_column() -> None:
    from app.sheet import TABS

    assert TABS["Documents"][-1] == "Summary"


class _Call:
    def __init__(self, result: object) -> None:
        self._result = result

    def execute(self) -> object:
        return self._result


class _FakeSheets:
    def __init__(self, titles: list[str]) -> None:
        self.titles = titles
        self.batches: list[object] = []
        self.updates: list[object] = []

    def spreadsheets(self) -> "_FakeSheets":
        return self

    def values(self) -> "_FakeSheets":
        return self

    def get(self, **_: object) -> _Call:
        sheets = [{"properties": {"title": t, "sheetId": i}} for i, t in enumerate(self.titles)]
        return _Call({"sheets": sheets})

    def batchUpdate(self, **kwargs: object) -> _Call:  # noqa: N802
        self.batches.append(kwargs["body"])
        return _Call({"replies": [{"addSheet": {"properties": {"sheetId": 77}}}]})

    def update(self, **kwargs: object) -> _Call:
        self.updates.append(kwargs["body"])
        return _Call({})


def test_ensure_tab_adds_facts_to_an_older_sheet_once() -> None:
    from app.sheet import ensure_tab

    old = _FakeSheets(["Documents", "Log"])
    assert ensure_tab(old, "s", "Facts") == 77
    assert old.updates == [{"values": [TABS["Facts"]]}]
    current = _FakeSheets(["Documents", "Facts"])
    assert ensure_tab(current, "s", "Facts") == 1
    assert current.batches == []
