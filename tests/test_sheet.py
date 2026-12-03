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
