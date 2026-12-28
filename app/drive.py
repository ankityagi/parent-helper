"""The family's Google Drive, reached with the narrow drive.file scope.

With drive.file the app can only see files and folders it created itself, so it
never sees the rest of the family's Drive.
"""

import datetime as dt
from dataclasses import dataclass
from typing import Any, Final

VAULT_FOLDER_NAME: Final = "Family Vault"
FOLDER_MIME: Final = "application/vnd.google-apps.folder"
# A private note on each file that only this app can see.
DATES_READ: Final = {"datesRead": "1"}


@dataclass(frozen=True)
class VaultFile:
    file_id: str
    link: str
    sha256: str  # empty for Google's own formats, such as the Index Sheet
    created: dt.datetime
    dates_read: bool = False  # its dates went through the reminder check (see scan.py)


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
            body={"name": name, "parents": [folder_id], "appProperties": DATES_READ},
            media_body=media,
            fields="id,webViewLink",
        )
        .execute()
    )
    return str(created["id"]), str(created["webViewLink"])


def list_files(drive: Any) -> list[VaultFile]:
    """Every file the bot has filed (drive.file shows us no others), oldest first."""
    files: list[VaultFile] = []
    token: str | None = None
    while True:
        page = (
            drive.files()
            .list(
                q=f"trashed = false and mimeType != '{FOLDER_MIME}'",
                fields="nextPageToken,files(id,webViewLink,sha256Checksum,createdTime,appProperties)",
                pageSize=1000,
                pageToken=token,
            )
            .execute()
        )
        files.extend(
            VaultFile(
                file_id=str(item["id"]),
                link=str(item.get("webViewLink", "")),
                sha256=str(item.get("sha256Checksum", "")),
                created=dt.datetime.fromisoformat(item["createdTime"]),
                dates_read="datesRead" in item.get("appProperties", {}),
            )
            for item in page.get("files", [])
        )
        token = page.get("nextPageToken")
        if not token:
            return sorted(files, key=lambda file: file.created)


def mark_dates_read(drive: Any, file_id: str) -> None:
    drive.files().update(fileId=file_id, body={"appProperties": DATES_READ}, fields="id").execute()


def trash_file(drive: Any, file_id: str) -> None:
    """Move one of our files to the trash. Google deletes it for good after 30 days."""
    drive.files().update(fileId=file_id, body={"trashed": True}, fields="id").execute()


def download_file(drive: Any, file_id: str, max_bytes: int) -> tuple[bytes, str, str]:
    """Read one of our files back into memory. Returns (bytes, mime type, name)."""
    import io

    from googleapiclient.http import MediaIoBaseDownload

    meta = drive.files().get(fileId=file_id, fields="mimeType,name,size").execute()
    if int(meta.get("size") or 0) > max_bytes:
        raise ValueError("file too large")
    buffer = io.BytesIO()
    downloader = MediaIoBaseDownload(buffer, drive.files().get_media(fileId=file_id))
    done = False
    while not done:
        _, done = downloader.next_chunk()
    return buffer.getvalue(), str(meta["mimeType"]), str(meta["name"])
