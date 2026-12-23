"""File storage and upload checks. Swap LocalStorage for an S3-compatible class to use object storage."""
import hashlib
import io
import os
import re
import uuid
import zipfile
from pathlib import Path

from fastapi import HTTPException, UploadFile

from ..config import get_settings
from ..db import SessionLocal
from ..models import FileBlob, UploadedFile

TYPES = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".tif": "image/tiff", ".tiff": "image/tiff",
         ".csv": "text/csv", ".txt": "text/plain", ".dat": "text/plain", ".asc": "text/plain", ".xy": "text/plain", ".jdx": "text/plain",
         ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}
MAGIC = {".pdf": (b"%PDF-",), ".png": (b"\x89PNG\r\n\x1a\n",), ".jpg": (b"\xff\xd8\xff",), ".jpeg": (b"\xff\xd8\xff",),
         ".tif": (b"II*\x00", b"MM\x00*"), ".tiff": (b"II*\x00", b"MM\x00*"), ".xlsx": (b"PK\x03\x04",)}


class LocalStorage:
    def __init__(self, root: str):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def path(self, key: str) -> Path:
        if not re.fullmatch(r"[0-9a-f]{32}(\.[a-z]{2,8})?", key):
            raise ValueError("Bad storage key")
        return self.root / key

    def put(self, data: bytes, ext: str = "") -> str:
        key = uuid.uuid4().hex + ext
        tmp = self.path(key).with_suffix(".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, self.path(key))
        return key

    def get(self, key: str) -> bytes:
        return self.path(key).read_bytes()

    def delete(self, key: str) -> None:
        self.path(key).unlink(missing_ok=True)


class DatabaseStorage:
    """Keeps files in PostgreSQL, for hosts whose disk is erased on restart."""
    def put(self, data: bytes, ext: str = "") -> str:
        key = uuid.uuid4().hex + ext
        with SessionLocal() as db:
            db.add(FileBlob(key=key, data=data))
            db.commit()
        return key

    def get(self, key: str) -> bytes:
        with SessionLocal() as db:
            b = db.get(FileBlob, key)
        if not b:
            raise RuntimeError("The stored file is missing.")
        return b.data

    def delete(self, key: str) -> None:
        with SessionLocal() as db:
            db.execute(FileBlob.__table__.delete().where(FileBlob.key == key))
            db.commit()


def storage() -> LocalStorage | DatabaseStorage:
    s = get_settings()
    return DatabaseStorage() if s.storage == "database" else LocalStorage(s.storage_dir)


def check(filename: str, data: bytes, allowed: set[str] | None = None) -> str:
    ext = Path(filename).suffix.lower()
    if ext not in TYPES or (allowed and ext not in allowed):
        raise HTTPException(415, f"This file type is not accepted here. Use {', '.join(sorted(allowed or TYPES))}.")
    if not data:
        raise HTTPException(422, "The file is empty.")
    if ext in MAGIC and not data.startswith(MAGIC[ext]):
        raise HTTPException(415, f"The file's contents do not match its {ext} extension.")
    if ext not in MAGIC and b"\x00" in data[:4096]:
        raise HTTPException(415, "This text file contains binary data.")
    if ext == ".xlsx":
        try:
            if sum(i.file_size for i in zipfile.ZipFile(io.BytesIO(data)).infolist()) > 300 * 1024 * 1024:
                raise HTTPException(413, "The workbook expands to more than 300 MB.")
        except zipfile.BadZipFile:
            raise HTTPException(415, "The workbook is damaged.")
    return ext


async def receive(up: UploadFile, allowed: set[str] | None = None) -> tuple[str, bytes, str]:
    limit = get_settings().max_upload_mb * 1024 * 1024
    data = await up.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"The file is larger than {get_settings().max_upload_mb} MB.")
    name = re.sub(r"[^\w .()\-+]", "_", os.path.basename(up.filename or "file"))[:200]
    return name, data, check(name, data, allowed)


def save(db, access, name: str, data: bytes, ext: str, purpose: str, annotation: str = "") -> UploadedFile:
    f = UploadedFile(project_id=access.pid, created_by=access.user.id, filename=name, storage_key=storage().put(data, ext), media_type=TYPES[ext],
                     size_bytes=len(data), sha256=hashlib.sha256(data).hexdigest(), purpose=purpose, annotation=annotation)
    db.add(f)
    db.flush()
    return f
