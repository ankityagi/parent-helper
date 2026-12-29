"""One copy of each paper: resends are caught on arrival, older copies once a day."""

import datetime as dt
import threading
from typing import Any
from unittest.mock import MagicMock

from app.dedupe import remove_copies
from app.drive import list_files, trash_file
from app.intake import file_document
from app.sheet import delete_rows
from app.whatsapp import IncomingMessage, Media
from tests.conftest import (
    ADMIN_KEY,
    FakeExtractor,
    FakeFamily,
    FakeMessenger,
    document_payload,
)
from tests.test_intake import ANKIT, LIC, MEMBERS, make_client, post

NOW = dt.datetime(2026, 12, 23, 9, 0, tzinfo=dt.UTC)


def doc_row(file_id: str, title: str, ids: str = "", summary: str = "s") -> list[str]:
    row = ["2026-12-01", "Ramesh Tyagi", "id", title, f"https://x/{file_id}", file_id, ids]
    return [*row, "yes", "no", "confirmed", "Ankit Tyagi", summary]


def vault(*papers: tuple[bytes, str, str, str]) -> FakeFamily:
    family = FakeFamily(dict(MEMBERS))
    for data, title, ids, summary in papers:
        file_id, _ = family.store_file("Ramesh Tyagi", title, "image/jpeg", data)
        family.append_rows("Documents", [doc_row(file_id, title, ids, summary)])
    return family


def test_a_file_sent_again_is_not_filed_again() -> None:
    client, messenger, family, extractor = make_client()
    post(client, document_payload(ANKIT.number, "wamid.1"))
    post(client, document_payload(ANKIT.number, "wamid.2"))
    assert len(family.stored) == len(family.rows["Documents"]) == len(family.rows["Dates"]) == 1
    assert len(extractor.calls) == 1  # no second read by the model
    assert messenger.sent == [
        (
            ANKIT.number,
            "I already have this one: LIC Jeevan Anand xxxx6789, Ramesh Tyagi. "
            "No second copy made.",
        )
    ]
    assert len(messenger.templates) == 1  # the family isn't told twice
    assert [row[2] for row in family.rows["Log"]] == ["added", "sent again"]


def test_a_different_photo_with_the_same_title_is_filed() -> None:
    client, messenger, family, _ = make_client()
    post(client, document_payload(ANKIT.number, "wamid.1"))
    messenger.media = Media(data=b"%PDF-1.7 the back side", mime_type="application/pdf")
    post(client, document_payload(ANKIT.number, "wamid.2"))
    assert len(family.stored) == len(family.rows["Documents"]) == 2


def test_a_paper_the_family_deleted_can_be_filed_again() -> None:
    client, _, family, _ = make_client()
    post(client, document_payload(ANKIT.number, "wamid.1"))
    family.trash_file("file-1")
    post(client, document_payload(ANKIT.number, "wamid.2"))
    assert len(family.stored) == 2


class SheetFails(FakeFamily):
    broken = "Documents"

    def append_rows(self, tab: str, rows: list[list[str]]) -> str | None:
        if tab == self.broken:
            self.broken = ""
            raise RuntimeError("Sheets is down")
        return super().append_rows(tab, rows)


def test_a_retry_reuses_the_upload_and_keeps_the_dates() -> None:
    family = SheetFails(dict(MEMBERS))
    client, messenger, _, _ = make_client(family=family)
    post(client, document_payload(ANKIT.number, "wamid.1"))
    post(client, document_payload(ANKIT.number, "wamid.2"))
    assert len(family.stored) == 1
    [doc] = family.rows["Documents"]
    assert doc[5] == "file-1"
    assert len(messenger.buttons) == 1  # its reminder offer still goes out


def test_the_same_photo_twice_at_the_same_moment_is_filed_once() -> None:
    family, messenger = FakeFamily(dict(MEMBERS)), FakeMessenger()
    start = threading.Barrier(8)

    def send(n: int) -> None:
        message = IncomingMessage(id=f"wamid.{n}", sender=ANKIT.number, type="image", media_id="m")
        start.wait()
        file_document(family, messenger, FakeExtractor(LIC), ANKIT, MEMBERS, message)

    threads = [threading.Thread(target=send, args=(n,)) for n in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(family.stored) == len(family.rows["Documents"]) == 1
    assert len(family.rows["Log"]) == 8


def test_clean_up_keeps_the_best_described_copy_of_each_paper() -> None:
    family = vault(
        (b"menu", "xxxx8628.pdf", "", ""),
        (b"aadhaar", "Aadhaar printout", "", "s"),
        (b"other", "Aadhaar card", "", "s"),
        (b"menu", "Menu", "", "s"),
        (b"aadhaar", "Aadhaar card", "xxxx1286", "s"),
        (b"menu", "Menu", "", "s"),
    )
    assert remove_copies(family, NOW) == 3
    assert [file.file_id for file in family.files] == ["file-3", "file-4", "file-5"]
    assert [row[5] for row in family.rows["Documents"]] == ["file-3", "file-4", "file-5"]
    assert sorted(row[1:4] for row in family.rows["Log"]) == [
        ["Bot", "removed copy", "Aadhaar printout"],
        ["Bot", "removed copy", "Menu"],
        ["Bot", "removed copy", "xxxx8628.pdf"],
    ]
    assert remove_copies(family, NOW) == 0


def test_clean_up_leaves_unindexed_and_brand_new_files_alone() -> None:
    family = vault((b"a", "A", "", "s"))
    family.store_file("Family", "loose", "image/jpeg", b"loose")
    family.store_file("Family", "loose", "image/jpeg", b"loose")
    assert remove_copies(family, NOW) == 0
    family.store_file("Family", "still filing", "image/jpeg", b"a")
    just_after = family.files[-1].created + dt.timedelta(minutes=1)
    assert remove_copies(family, just_after) == 0
    assert len(family.files) == 4


def test_clean_up_finishes_a_run_that_stopped_before_the_trash() -> None:
    family = vault((b"a", "A", "", "s"))
    family.store_file("Family", "A", "image/jpeg", b"a")
    assert remove_copies(family, NOW) == 1
    assert [file.file_id for file in family.files] == ["file-1"]


def test_clean_up_leaves_one_live_reminder_per_date() -> None:
    family = vault((b"a", "Passport", "", "s"), (b"a", "Passport", "", "s"))
    renewal = ["Passport", "Ramesh Tyagi", "renewal", "2029-02-24", "", "30,7,1"]
    family.rows["Dates"] = [
        [*renewal, "pending"],
        ["Someone else's", "Esha", "renewal", "2029-02-24", "", "30,7,1", "confirmed"],
        [*renewal, "confirmed"],
    ]
    remove_copies(family, NOW)
    assert family.cell_writes == [("Dates!G2:G2", "done")]


class DriveFails(FakeFamily):
    def vault_files(self) -> list[Any]:
        raise RuntimeError("Drive is down")


def test_daily_job_cleans_up_and_still_reminds_when_drive_is_down() -> None:
    headers = {"x-cron-key": ADMIN_KEY}
    family = vault((b"a", "A", "", "s"), (b"a", "A", "", "s"))
    client, *_ = make_client(family=family)
    assert client.post("/cron/reminders", headers=headers).json() == {
        "sent": 0,
        "copies_removed": 1,
        "papers_scanned": 0,
    }
    client, *_ = make_client(family=DriveFails(dict(MEMBERS)))
    response = client.post("/cron/reminders", headers=headers)
    assert (response.status_code, response.json()["copies_removed"]) == (200, 0)


def test_drive_listing_reads_every_page_and_trash_is_not_a_delete() -> None:
    drive = MagicMock()
    item = {"id": "b", "webViewLink": "https://b", "sha256Checksum": "bb"}
    drive.files().list().execute.side_effect = [
        {"files": [{**item, "createdTime": "2026-12-23T06:02:05.179Z"}], "nextPageToken": "t"},
        {"files": [{"id": "sheet", "createdTime": "2026-12-06T09:48:47.668Z"}]},
    ]
    files = list_files(drive)
    assert [(file.file_id, file.sha256) for file in files] == [("sheet", ""), ("b", "bb")]
    assert drive.files().list.call_args.kwargs["pageToken"] == "t"
    trash_file(drive, "b")
    assert drive.files().update.call_args.kwargs["body"] == {"trashed": True}
    drive.files().delete.assert_not_called()


def test_rows_are_deleted_from_the_bottom_up() -> None:
    sheets = MagicMock()
    delete_rows(sheets, "sheet", 7, [3, 9])
    requests = sheets.spreadsheets().batchUpdate.call_args.kwargs["body"]["requests"]
    ranges = [request["deleteDimension"]["range"] for request in requests]
    assert [(r["startIndex"], r["endIndex"]) for r in ranges] == [(8, 9), (2, 3)]
    assert {r["sheetId"] for r in ranges} == {7}
