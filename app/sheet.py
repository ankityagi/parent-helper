"""The "Family Index" Google Sheet: the alpha's index and the kids' dashboard.

The Sheet lives in the family's own Drive, next to their documents. The bot
creates it once, writes rows to it, and reads it back for lookups.
"""

from dataclasses import dataclass
from typing import Any, Final

SHEET_TITLE: Final = "Family Index"
MAX_ROWS: Final = 1000

# Tab name -> column headers. Order matters: rows are written by position.
TABS: Final[dict[str, list[str]]] = {
    "Documents": [
        "Added on",
        "Person",
        "Category",
        "Title",
        "Drive link",
        "File id",
        "Masked ids",
        "Sensitive",
        "Top 5",
        "Status",
        "Added by",
        "Summary",
    ],
    "Dates": [
        "Document",
        "Person",
        "Kind",
        "Due on",
        "Amount",
        "Remind days",
        "Status",
    ],
    "Medicines": ["Person", "Name", "Dose", "Schedule", "Source document", "Active"],
    "Contacts": ["Person", "Name", "Role", "Phone"],
    "Members": ["Name", "WhatsApp number", "Role", "Language"],
    "Log": ["Time", "Member", "Action", "Document", "WhatsApp message id"],
    # Things a member told the bot in a text: a doctor's number, a PAN, a locker number.
    "Facts": ["Added on", "Person", "Topic", "Fact", "Sensitive", "Added by"],
}

YES_NO: Final = ["yes", "no"]
# (tab, column header) -> allowed values, shown as a dropdown in the Sheet.
DROPDOWNS: Final[dict[tuple[str, str], list[str]]] = {
    ("Documents", "Category"): [
        "insurance",
        "bank",
        "property",
        "id",
        "medical",
        "pension",
        "tax",
        "other",
    ],
    ("Documents", "Sensitive"): YES_NO,
    ("Documents", "Top 5"): YES_NO,
    ("Documents", "Status"): ["pending", "confirmed"],
    ("Dates", "Kind"): [
        "expiry",
        "birthday",
        "maturity",
        "premium",
        "renewal",
        "life certificate",
        "tax",
        "other",
    ],
    ("Dates", "Status"): ["pending", "confirmed", "done"],
    ("Medicines", "Active"): YES_NO,
    ("Members", "Role"): ["admin", "sibling", "parent"],
    ("Members", "Language"): ["english", "hindi", "hinglish"],
    ("Facts", "Sensitive"): YES_NO,
}


def _dropdown_request(tab: str, header: str, tab_id: int) -> dict[str, Any]:
    column = TABS[tab].index(header)
    return {
        "setDataValidation": {
            "range": {
                "sheetId": tab_id,
                "startRowIndex": 1,
                "endRowIndex": MAX_ROWS,
                "startColumnIndex": column,
                "endColumnIndex": column + 1,
            },
            "rule": {
                "condition": {
                    "type": "ONE_OF_LIST",
                    "values": [{"userEnteredValue": value} for value in DROPDOWNS[(tab, header)]],
                },
                "showCustomUi": True,
                "strict": True,
            },
        }
    }


def write_dropdown(sheets: Any, sheet_id: str, tab: str, header: str, tab_id: int) -> None:
    """Bring an older Sheet's dropdown up to date (e.g. new kinds of dates)."""
    sheets.spreadsheets().batchUpdate(
        spreadsheetId=sheet_id, body={"requests": [_dropdown_request(tab, header, tab_id)]}
    ).execute()


def build_setup_requests(first_sheet_id: int) -> list[dict[str, Any]]:
    """Sheets API batchUpdate requests that turn a blank spreadsheet into the index."""
    requests: list[dict[str, Any]] = []
    sheet_ids: dict[str, int] = {}
    for index, (tab, headers) in enumerate(TABS.items()):
        sheet_id = first_sheet_id if index == 0 else index
        sheet_ids[tab] = sheet_id
        properties = {
            "sheetId": sheet_id,
            "title": tab,
            "index": index,
            "gridProperties": {"frozenRowCount": 1, "columnCount": len(headers)},
        }
        if index == 0:
            requests.append(
                {
                    "updateSheetProperties": {
                        "properties": properties,
                        "fields": "title,index,gridProperties(frozenRowCount,columnCount)",
                    }
                }
            )
        else:
            requests.append({"addSheet": {"properties": properties}})
        requests.append(
            {
                "updateCells": {
                    "start": {"sheetId": sheet_id, "rowIndex": 0, "columnIndex": 0},
                    "rows": [
                        {
                            "values": [
                                {
                                    "userEnteredValue": {"stringValue": header},
                                    "userEnteredFormat": {"textFormat": {"bold": True}},
                                }
                                for header in headers
                            ]
                        }
                    ],
                    "fields": "userEnteredValue,userEnteredFormat.textFormat.bold",
                }
            }
        )
        # Warn (not block) anyone editing the header row, so the bot can keep reading it.
        requests.append(
            {
                "addProtectedRange": {
                    "protectedRange": {
                        "range": {"sheetId": sheet_id, "startRowIndex": 0, "endRowIndex": 1},
                        "description": "Header row: the bot reads columns by these names",
                        "warningOnly": True,
                    }
                }
            }
        )
    # Keep WhatsApp numbers as typed ("+91 98765 43210") instead of turning them into numbers.
    number_column = TABS["Members"].index("WhatsApp number")
    requests.append(
        {
            "repeatCell": {
                "range": {
                    "sheetId": sheet_ids["Members"],
                    "startRowIndex": 1,
                    "endRowIndex": MAX_ROWS,
                    "startColumnIndex": number_column,
                    "endColumnIndex": number_column + 1,
                },
                "cell": {"userEnteredFormat": {"numberFormat": {"type": "TEXT"}}},
                "fields": "userEnteredFormat.numberFormat",
            }
        }
    )
    requests.extend(_dropdown_request(tab, header, sheet_ids[tab]) for tab, header in DROPDOWNS)
    return requests


def create_index_sheet(sheets: Any, drive: Any, folder_id: str) -> str:
    """Create the Family Index inside the Vault folder and return its id."""
    created = (
        drive.files()
        .create(
            body={
                "name": SHEET_TITLE,
                "mimeType": "application/vnd.google-apps.spreadsheet",
                "parents": [folder_id],
            },
            fields="id",
        )
        .execute()
    )
    sheet_id: str = created["id"]
    meta = sheets.spreadsheets().get(spreadsheetId=sheet_id, fields="sheets.properties").execute()
    first_sheet_id = meta["sheets"][0]["properties"]["sheetId"]
    sheets.spreadsheets().batchUpdate(
        spreadsheetId=sheet_id, body={"requests": build_setup_requests(first_sheet_id)}
    ).execute()
    return sheet_id


@dataclass(frozen=True)
class Member:
    name: str
    number: str  # digits only, with country code, as WhatsApp sends it
    role: str
    language: str


def normalize_number(raw: str) -> str:
    """'+91 98765-43210' -> '919876543210'. A leading 00 is treated like +."""
    digits = "".join(ch for ch in raw if ch.isdigit())
    return digits[2:] if digits.startswith("00") else digits


def _cell_text(cell: object) -> str:
    """Sheets turns '+91 98765 43210' typed into a cell into the number 919876543210."""
    if isinstance(cell, float) and cell.is_integer():
        return str(int(cell))
    return str(cell).strip()


def parse_members(rows: list[list[object]]) -> dict[str, Member]:
    """Members tab rows (without the header) -> members keyed by WhatsApp number."""
    members: dict[str, Member] = {}
    for row in rows:
        cells = [*row, "", "", "", ""][:4]
        name, number, role, language = (_cell_text(cell) for cell in cells)
        normalized = normalize_number(number)
        if name and len(normalized) >= 8:
            members[normalized] = Member(
                name=name,
                number=normalized,
                role=role.lower() or "sibling",
                language=language.lower() or "english",
            )
    return members


MIN_LOCAL_DIGITS: Final = 10


def find_member(members: dict[str, Member], sender: str) -> Member | None:
    """Exact match on the WhatsApp id, else a member typed without the country code."""
    exact = members.get(sender)
    if exact is not None:
        return exact
    matches = [
        member
        for number, member in members.items()
        if len(number) >= MIN_LOCAL_DIGITS and sender.endswith(number)
    ]
    return matches[0] if len(matches) == 1 else None


def read_members(sheets: Any, sheet_id: str) -> dict[str, Member]:
    result = (
        sheets.spreadsheets()
        .values()
        # Unformatted, so a number the Sheet shows as 9.19877E+11 comes back whole.
        .get(
            spreadsheetId=sheet_id,
            range=f"Members!A2:D{MAX_ROWS}",
            valueRenderOption="UNFORMATTED_VALUE",
        )
        .execute()
    )
    return parse_members(result.get("values", []))


def append_rows(sheets: Any, sheet_id: str, tab: str, rows: list[list[str]]) -> str | None:
    """Add rows at the bottom of a tab and return the A1 range they landed in.

    RAW input, so a title like "=HYPERLINK(...)" stays text and can't run as a formula.
    """
    if not rows:
        return None
    result = (
        sheets.spreadsheets()
        .values()
        .append(
            spreadsheetId=sheet_id,
            range=f"{tab}!A1",
            valueInputOption="RAW",
            insertDataOption="INSERT_ROWS",
            body={"values": rows},
        )
        .execute()
    )
    updated = result.get("updates", {}).get("updatedRange")
    return str(updated) if updated else None


def write_headers(sheets: Any, sheet_id: str, tab: str) -> None:
    """Bring an older Sheet's header row up to date (e.g. the Summary column)."""
    sheets.spreadsheets().values().update(
        spreadsheetId=sheet_id,
        range=f"{tab}!A1",
        valueInputOption="RAW",
        body={"values": [TABS[tab]]},
    ).execute()


def read_rows(sheets: Any, sheet_id: str, tab: str) -> list[list[str]]:
    """All rows of a tab below the header, as text, padded to the tab's width."""
    width = len(TABS[tab])
    result = (
        sheets.spreadsheets()
        .values()
        .get(spreadsheetId=sheet_id, range=f"{tab}!A2:{_column(width)}{MAX_ROWS}")
        .execute()
    )
    return [[*map(str, row), *[""] * width][:width] for row in result.get("values", [])]


def ensure_tab(sheets: Any, sheet_id: str, tab: str) -> int:
    """Return the tab's sheetId, adding it (with its header row) to an older Sheet first."""
    meta = sheets.spreadsheets().get(spreadsheetId=sheet_id, fields="sheets.properties").execute()
    for entry in meta.get("sheets", []):
        properties = entry["properties"]
        if properties.get("title") == tab:
            return int(properties["sheetId"])
    added = (
        sheets.spreadsheets()
        .batchUpdate(
            spreadsheetId=sheet_id,
            body={
                "requests": [
                    {
                        "addSheet": {
                            "properties": {
                                "title": tab,
                                "gridProperties": {
                                    "frozenRowCount": 1,
                                    "columnCount": len(TABS[tab]),
                                },
                            }
                        }
                    }
                ]
            },
        )
        .execute()
    )
    write_headers(sheets, sheet_id, tab)
    return int(added["replies"][0]["addSheet"]["properties"]["sheetId"])


def tab_url(sheet_id: str, tab_id: int) -> str:
    return f"https://docs.google.com/spreadsheets/d/{sheet_id}/edit#gid={tab_id}"


def set_cells(sheets: Any, sheet_id: str, a1_range: str, value: str) -> None:
    """Write one value into every cell of a column range, e.g. Dates!G5:G6."""
    start, _, end = a1_range.partition("!")[2].partition(":")
    first = int("".join(ch for ch in start if ch.isdigit()))
    last = int("".join(ch for ch in (end or start) if ch.isdigit()))
    sheets.spreadsheets().values().update(
        spreadsheetId=sheet_id,
        range=a1_range,
        valueInputOption="RAW",
        body={"values": [[value]] * (last - first + 1)},
    ).execute()


def delete_rows(sheets: Any, sheet_id: str, tab_id: int, rows: list[int]) -> None:
    """Remove whole rows, given their numbers as the Sheet shows them (the header is 1)."""
    if not rows:
        return
    requests = [
        {
            "deleteDimension": {
                "range": {
                    "sheetId": tab_id,
                    "dimension": "ROWS",
                    "startIndex": row - 1,
                    "endIndex": row,
                }
            }
        }
        # From the bottom up, so removing one doesn't move the others.
        for row in sorted(set(rows), reverse=True)
    ]
    sheets.spreadsheets().batchUpdate(spreadsheetId=sheet_id, body={"requests": requests}).execute()


def _column(number: int) -> str:
    """1 -> A, 12 -> L."""
    name = ""
    while number:
        number, rem = divmod(number - 1, 26)
        name = chr(65 + rem) + name
    return name


def status_range(tab: str, appended: str) -> str:
    """'Dates!A5:G6' -> 'Dates!G5:G6': the Status cells of rows we just appended."""
    column = _column(TABS[tab].index("Status") + 1)
    cells = appended.partition("!")[2]
    rows = ["".join(ch for ch in part if ch.isdigit()) for part in cells.split(":")]
    return f"{tab}!{column}{rows[0]}:{column}{rows[-1]}"
