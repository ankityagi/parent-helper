"""The family's Google Drive, reached with the narrow drive.file scope.

With drive.file the app can only see files and folders it created itself, so it
never sees the rest of the family's Drive.
"""

from typing import Any, Final

VAULT_FOLDER_NAME: Final = "Family Vault"
FOLDER_MIME: Final = "application/vnd.google-apps.folder"


def create_folder(drive: Any, name: str, parent_id: str | None = None) -> str:
    body: dict[str, Any] = {"name": name, "mimeType": FOLDER_MIME}
    if parent_id:
        body["parents"] = [parent_id]
    created = drive.files().create(body=body, fields="id").execute()
    folder_id: str = created["id"]
    return folder_id


def create_vault(drive: Any) -> str:
    """Create the top-level Family Vault folder and return its id."""
    return create_folder(drive, VAULT_FOLDER_NAME)


def folder_url(folder_id: str) -> str:
    return f"https://drive.google.com/drive/folders/{folder_id}"


def sheet_url(sheet_id: str) -> str:
    return f"https://docs.google.com/spreadsheets/d/{sheet_id}/edit"


def find_or_create_folder(drive: Any, name: str, parent_id: str) -> str:
    """A person's subfolder in the Vault. drive.file lets us see folders we created."""
    escaped = name.replace("\\", "\\\\").replace("'", "\\'")
    query = (
        f"name = '{escaped}' and '{parent_id}' in parents "
        f"and mimeType = '{FOLDER_MIME}' and trashed = false"
    )
    found = drive.files().list(q=query, fields="files(id)", pageSize=1).execute()
    files = found.get("files", [])
    if files:
        folder_id: str = files[0]["id"]
        return folder_id
    return create_folder(drive, name, parent_id)


def upload_file(drive: Any, folder_id: str, name: str, mime: str, data: bytes) -> tuple[str, str]:
    """Stream bytes from memory into Drive. Returns (file id, link to view it)."""
    import io

    from googleapiclient.http import MediaIoBaseUpload

    media = MediaIoBaseUpload(io.BytesIO(data), mimetype=mime, resumable=False)
    created = (
        drive.files()
        .create(
            body={"name": name, "parents": [folder_id]},
            media_body=media,
            fields="id,webViewLink",
        )
        .execute()
    )
    return str(created["id"]), str(created["webViewLink"])
