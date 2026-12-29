"""Uploaded files: type checks by content, private storage, permission-checked downloads."""

import hashlib
import io
import re
import uuid
import zipfile
from pathlib import Path

from fastapi import UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.errors import Invalid, NotFound
from app.models.rfq import Document

_OOXML = "application/vnd.openxmlformats-officedocument."
TYPES = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".xlsx": _OOXML + "spreadsheetml.sheet",
    ".docx": _OOXML + "wordprocessingml.document",
    ".csv": "text/csv",
    ".txt": "text/plain",
}

# Which staff permission each document kind needs.
KIND_PERMISSION = {
    "rfq_attachment": "rfq.view",
    "customer_po": "quote.view",
    "supplier_offer": "supplier.view",
    "order_document": "order.view",
    "package_photo": "order.view",
    "delivery_proof": "order.view",
    "ticket_attachment": "ticket.view",
    "return_photo": "return.view",
}


def _content_matches(ext: str, data: bytes) -> bool:
    if ext == ".pdf":
        return data.startswith(b"%PDF-")
    if ext == ".png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if ext in (".jpg", ".jpeg"):
        return data.startswith(b"\xff\xd8\xff")
    if ext in (".xlsx", ".docx"):
        try:
            names = zipfile.ZipFile(io.BytesIO(data)).namelist()
        except zipfile.BadZipFile:
            return False
        folder = "xl/" if ext == ".xlsx" else "word/"
        return any(n.startswith(folder) for n in names) and not any("vbaproject" in n.lower() for n in names)
    try:
        return "\x00" not in data.decode("utf-8")
    except UnicodeDecodeError:
        return False


def read_uploads(files: list[UploadFile]) -> list[tuple[str, str, bytes]]:
    """Validate every file before anything is written. Returns (name, content type, data)."""
    s = get_settings()
    files = [f for f in files if f.filename]
    if len(files) > s.max_files_per_request:
        raise Invalid(f"Attach at most {s.max_files_per_request} files.", fields={"files": "Too many files."})
    result = []
    for f in files:
        name = re.sub(r"[^\w.() -]", "_", Path(f.filename.replace("\\", "/")).name)[-150:]
        ext = Path(name).suffix.lower()
        data = f.file.read(s.max_upload_mb * 1024 * 1024 + 1)
        problem = None
        if ext not in TYPES:
            problem = "is not an accepted type. Use PDF, PNG, JPG, XLSX, DOCX, CSV or TXT."
        elif not data:
            problem = "is empty."
        elif len(data) > s.max_upload_mb * 1024 * 1024:
            problem = f"is larger than {s.max_upload_mb} MB."
        elif not _content_matches(ext, data):
            problem = f"does not look like a real {ext} file."
        if problem:
            raise Invalid(f"{name} {problem}", fields={"files": f"{name} {problem}"})
        result.append((name, TYPES[ext], data))
    return result


def store(
    db: Session, files: list[tuple[str, str, bytes]], entity, kind: str, *, org_id, customer_visible: bool,
    uploaded_by_id=None,
) -> list[Document]:
    db.flush()
    documents = []
    for name, content_type, data in files:
        key = uuid.uuid4().hex
        path = Path(get_settings().storage_dir) / key[:2] / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        documents.append(
            Document(
                org_id=org_id, entity_type=entity.__tablename__, entity_id=entity.id, kind=kind, filename=name,
                content_type=content_type, size=len(data), sha256=hashlib.sha256(data).hexdigest(),
                storage_key=key, customer_visible=customer_visible, uploaded_by_id=uploaded_by_id,
            )
        )
    db.add_all(documents)
    db.flush()
    return documents


def documents_for(db: Session, entity, *, customer: bool = False) -> list[dict]:
    query = select(Document).where(
        Document.entity_type == entity.__tablename__, Document.entity_id == entity.id
    ).order_by(Document.created_at)
    if customer:
        query = query.where(Document.customer_visible)
    keys = ["id", "kind", "filename", "content_type", "size", "created_at"]
    if not customer:
        keys += ["customer_visible", "scan_status"]
    return [{k: getattr(d, k) for k in keys} for d in db.scalars(query)]


def download(document: Document) -> FileResponse:
    path = Path(get_settings().storage_dir) / document.storage_key[:2] / document.storage_key
    if not path.is_file():
        raise NotFound("File")
    # Always an attachment, so an uploaded file never renders on our origin.
    return FileResponse(path, media_type=document.content_type, filename=document.filename,
                        content_disposition_type="attachment")
