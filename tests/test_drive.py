from unittest.mock import MagicMock

from app.drive import find_or_create_folder, upload_file


def test_existing_person_folder_is_reused_and_names_are_escaped() -> None:
    drive = MagicMock()
    drive.files().list().execute.return_value = {"files": [{"id": "folder-9"}]}
    assert find_or_create_folder(drive, "Mary D'Souza", "vault-1") == "folder-9"
    query = drive.files().list.call_args.kwargs["q"]
    assert "name = 'Mary D\\'Souza'" in query
    assert "'vault-1' in parents" in query
    drive.files().create.assert_not_called()


def test_missing_person_folder_is_created_in_the_vault() -> None:
    drive = MagicMock()
    drive.files().list().execute.return_value = {"files": []}
    drive.files().create().execute.return_value = {"id": "new-folder"}
    assert find_or_create_folder(drive, "Ramesh Tyagi", "vault-1") == "new-folder"
    body = drive.files().create.call_args.kwargs["body"]
    assert body["parents"] == ["vault-1"]


def test_upload_streams_from_memory() -> None:
    drive = MagicMock()
    drive.files().create().execute.return_value = {"id": "f1", "webViewLink": "https://x"}
    assert upload_file(drive, "folder", "a.pdf", "application/pdf", b"%PDF") == ("f1", "https://x")
    kwargs = drive.files().create.call_args.kwargs
    assert kwargs["body"] == {
        "name": "a.pdf",
        "parents": ["folder"],
        "appProperties": {"datesRead": "1"},
    }
    assert kwargs["media_body"].mimetype() == "application/pdf"
