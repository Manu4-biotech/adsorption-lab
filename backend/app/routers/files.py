import uuid
from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, Response, UploadFile
from sqlalchemy import select

from ..models import UploadedFile
from ..security import Access, editor, viewer
from ..services import storage as st
from ..services.crud import commit
from ..util import audit, get_scoped, to_dict

router = APIRouter(prefix="/projects/{pid}/files", tags=["files"])


@router.get("")
def list_(a: Access = Depends(viewer)):
    return [to_dict(f, exclude=("storage_key",)) for f in a.db.scalars(select(UploadedFile).where(UploadedFile.project_id == a.pid).order_by(UploadedFile.created_at.desc()))]


@router.post("", status_code=201)
async def upload(file: UploadFile, annotation: str = Form("", max_length=5000), a: Access = Depends(editor)):
    f = st.save(a.db, a, *await st.receive(file), "attachment", annotation)
    audit(a.db, a.user, a.pid, "upload", "file", f.id, title=f.filename, sha256=f.sha256)
    a.db.commit()
    return to_dict(f, exclude=("storage_key",))


@router.get("/{id}/download")
def download(id: uuid.UUID, inline: bool = False, a: Access = Depends(viewer)):
    f = get_scoped(a.db, UploadedFile, a.pid, id, "File")
    # Only formats a browser cannot run as a page may be shown inline.
    show = inline and f.media_type in ("image/png", "image/jpeg", "application/pdf")
    return Response(st.storage().get(f.storage_key), media_type=f.media_type, headers={"Content-Disposition": f"{'inline' if show else 'attachment'}; filename*=UTF-8''{quote(f.filename)}", "Cache-Control": "private, no-store"})


@router.delete("/{id}", status_code=204)
def remove(id: uuid.UUID, a: Access = Depends(editor)):
    f = get_scoped(a.db, UploadedFile, a.pid, id, "File")
    key = f.storage_key
    audit(a.db, a.user, a.pid, "delete", "file", id, title=f.filename)
    a.db.delete(f)
    commit(a.db, "This file is the source of other records, so it is kept.")
    st.storage().path(key).unlink(missing_ok=True)
