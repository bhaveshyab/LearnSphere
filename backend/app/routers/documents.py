from pathlib import Path
from urllib.parse import urlparse

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import can_view_course, get_current_user
from ..models import Course, Document, DocumentChunk, Folder, Lesson, LessonSource, User
from ..schemas import DocumentUpdateBody, FolderBody, PasteBody, UrlBody
from ..serializers import doc_out
from ..services.documents import ExtractionError, process_document_job, validate_public_url
from ..services.storage import delete_stored, save_bytes
from ..services.upload_validation import document_content_ok

router = APIRouter(tags=["documents"])
ALLOWED_TYPES = {"pdf", "epub", "docx", "txt", "md"}
MIME_BY_TYPE = {"pdf": "application/pdf", "epub": "application/epub+zip", "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                "txt": "text/plain", "md": "text/markdown"}


def _folder_ok(db, folder_id, user_id):
    if not folder_id:
        return None
    folder = db.get(Folder, folder_id)
    if not folder or folder.user_id != user_id:
        raise HTTPException(status_code=404, detail="Folder not found.")
    return folder.id


@router.get("/documents")
def list_documents(q: str | None = None, folder_id: str | None = None, status: str | None = None,
                   user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    stmt = select(Document).where(Document.user_id == user.id)
    if folder_id == "none":
        stmt = stmt.where(Document.folder_id.is_(None))
    elif folder_id:
        stmt = stmt.where(Document.folder_id == folder_id)
    if status:
        stmt = stmt.where(Document.status == status)
    if q and q.strip():
        like = f"%{q.strip()[:100]}%"
        stmt = stmt.where(or_(Document.title.ilike(like), Document.original_name.ilike(like),
                              Document.extracted_text.ilike(like)))
    docs = db.scalars(stmt.order_by(Document.created_at.desc())).all()
    return {"documents": [doc_out(d) for d in docs], "total": len(docs)}


@router.post("/documents/upload", status_code=202)
async def upload_document(background: BackgroundTasks, file: UploadFile = File(...), title: str | None = Form(default=None),
                          folder_id: str | None = Form(default=None), user: User = Depends(get_current_user),
                          db: Session = Depends(get_db)):
    ext = Path(file.filename or "").suffix.lower().lstrip(".")
    if ext not in ALLOWED_TYPES:
        raise HTTPException(status_code=415, detail="Unsupported file. Upload a PDF, EPUB, DOCX, TXT or Markdown file.")
    data = await file.read()
    if not data:
        raise HTTPException(status_code=422, detail="The selected file is empty.")
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"File is larger than the {settings.max_upload_mb} MB limit.")
    if not document_content_ok(ext, data):
        raise HTTPException(status_code=415, detail=f"This file does not look like a valid .{ext} file. Choose a real PDF, EPUB, DOCX, TXT or Markdown file.")
    folder = _folder_ok(db, folder_id, user.id)
    doc = Document(user_id=user.id, folder_id=folder, title=(title or "").strip()[:300] or (Path(file.filename or "Untitled").stem[:300]),
                   original_name=(file.filename or f"upload.{ext}")[:300], file_type=ext, size_bytes=len(data),
                   status="uploaded", progress=0)
    db.add(doc)
    db.flush()
    try:
        doc.storage_path = save_bytes(f"{doc.id}.{ext}", data, file.content_type or MIME_BY_TYPE.get(ext, "application/octet-stream"))
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=502, detail=f"Could not store the file: {exc}") from exc
    db.commit()
    db.refresh(doc)
    background.add_task(process_document_job, doc.id)
    return doc_out(doc)


@router.post("/documents/paste", status_code=202)
def paste_document(body: PasteBody, background: BackgroundTasks, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if len(body.text.strip()) < 20:
        raise HTTPException(status_code=422, detail="Paste at least 20 characters of notes.")
    folder = _folder_ok(db, body.folder_id, user.id)
    doc = Document(user_id=user.id, folder_id=folder, title=body.title.strip()[:300], original_name="Pasted notes.txt",
                   file_type="txt", size_bytes=len(body.text.encode("utf-8")), status="uploaded", progress=0)
    db.add(doc)
    db.flush()
    try:
        doc.storage_path = save_bytes(f"{doc.id}.txt", body.text.encode("utf-8"), "text/plain; charset=utf-8")
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=502, detail=f"Could not store the notes: {exc}") from exc
    db.commit()
    db.refresh(doc)
    background.add_task(process_document_job, doc.id)
    return doc_out(doc)


@router.post("/documents/url", status_code=202)
def url_document(body: UrlBody, background: BackgroundTasks, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    parsed = urlparse(body.url.strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise HTTPException(status_code=422, detail="Enter a full http(s) URL.")
    host = parsed.netloc.lower()
    if "youtube.com" in host or "youtu.be" in host:
        kind = "youtube"
        default_title = "YouTube video"
    else:
        kind = "web"
        default_title = parsed.netloc + parsed.path[:80]
        try:
            validate_public_url(body.url.strip())
        except ExtractionError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    folder = _folder_ok(db, body.folder_id, user.id)
    doc = Document(user_id=user.id, folder_id=folder, title=(body.title or "").strip()[:300] or default_title[:300],
                   original_name=body.url.strip()[:300], file_type=kind, source_url=body.url.strip(), size_bytes=0,
                   status="uploaded", progress=0)
    db.add(doc)
    db.commit()
    db.refresh(doc)
    background.add_task(process_document_job, doc.id)
    return doc_out(doc)


@router.get("/documents/{document_id}")
def get_document(document_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc = db.get(Document, document_id)
    if not doc or doc.user_id != user.id:
        raise HTTPException(status_code=404, detail="Document not found.")
    data = doc_out(doc, include_preview=True)
    folder = db.get(Folder, doc.folder_id) if doc.folder_id else None
    data["folder_name"] = folder.name if folder else None
    return data


@router.get("/documents/{document_id}/chunks")
def document_chunks(document_id: str, offset: int = 0, limit: int = 30, user: User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    doc = db.get(Document, document_id)
    if not doc or doc.user_id != user.id:
        raise HTTPException(status_code=404, detail="Document not found.")
    total = db.scalar(select(func.count()).select_from(DocumentChunk).where(DocumentChunk.document_id == doc.id)) or 0
    rows = db.scalars(select(DocumentChunk).where(DocumentChunk.document_id == doc.id)
                      .order_by(DocumentChunk.chunk_index).offset(max(0, offset)).limit(max(1, min(100, limit)))).all()
    return {"total": total, "offset": offset, "limit": limit,
            "chunks": [{"id": c.id, "chunk_index": c.chunk_index, "label": c.label, "content": c.content,
                        "locator": c.locator or {}, "page_number": c.page_number, "section": c.section,
                        "token_count": c.token_count} for c in rows]}


@router.patch("/documents/{document_id}")
def update_document(document_id: str, body: DocumentUpdateBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc = db.get(Document, document_id)
    if not doc or doc.user_id != user.id:
        raise HTTPException(status_code=404, detail="Document not found.")
    if body.title is not None:
        if len(body.title.strip()) < 1:
            raise HTTPException(status_code=422, detail="Title cannot be empty.")
        doc.title = body.title.strip()[:300]
    if "folder_id" in body.model_fields_set:
        doc.folder_id = _folder_ok(db, body.folder_id, user.id)
    db.commit()
    return doc_out(doc)


@router.post("/documents/{document_id}/reprocess", status_code=202)
def reprocess_document(document_id: str, background: BackgroundTasks, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc = db.get(Document, document_id)
    if not doc or doc.user_id != user.id:
        raise HTTPException(status_code=404, detail="Document not found.")
    if doc.status == "processing":
        raise HTTPException(status_code=409, detail="This document is already processing.")
    doc.status = "uploaded"
    doc.progress = 0
    doc.error = None
    db.commit()
    background.add_task(process_document_job, doc.id)
    return doc_out(doc)


@router.delete("/documents/{document_id}")
def delete_document(document_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc = db.get(Document, document_id)
    if not doc or doc.user_id != user.id:
        raise HTTPException(status_code=404, detail="Document not found.")
    stored = doc.storage_path
    db.delete(doc)
    db.commit()
    delete_stored(stored)
    return {"ok": True}


@router.get("/folders")
def list_folders(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    folders = db.scalars(select(Folder).where(Folder.user_id == user.id).order_by(Folder.name)).all()
    counts = dict(db.execute(select(Document.folder_id, func.count(Document.id)).where(Document.user_id == user.id)
                             .group_by(Document.folder_id)).all())
    return [{"id": f.id, "name": f.name, "count": counts.get(f.id, 0), "created_at": f.created_at.isoformat() + "Z"} for f in folders]


@router.post("/folders", status_code=201)
def create_folder(body: FolderBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    name = body.name.strip()
    if db.scalar(select(Folder).where(Folder.user_id == user.id, func.lower(Folder.name) == name.lower())):
        raise HTTPException(status_code=409, detail="A folder with this name already exists.")
    f = Folder(user_id=user.id, name=name)
    db.add(f)
    db.commit()
    return {"id": f.id, "name": f.name, "count": 0, "created_at": f.created_at.isoformat() + "Z"}


@router.delete("/folders/{folder_id}")
def delete_folder(folder_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    f = db.get(Folder, folder_id)
    if not f or f.user_id != user.id:
        raise HTTPException(status_code=404, detail="Folder not found.")
    for doc in db.scalars(select(Document).where(Document.folder_id == f.id)).all():
        doc.folder_id = None
    db.delete(f)
    db.commit()
    return {"ok": True}


@router.get("/chunks/{chunk_id}")
def get_chunk(chunk_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    chunk = db.get(DocumentChunk, chunk_id)
    if not chunk:
        raise HTTPException(status_code=404, detail="Source passage not found.")
    doc = db.get(Document, chunk.document_id)
    allowed = bool(doc and doc.user_id == user.id)
    if not allowed:
        # A shared or public course may cite this chunk; show the passage as evidence.
        rows = db.scalars(select(LessonSource).where(LessonSource.chunk_id == chunk_id)).all()
        for ls in rows:
            lesson = db.get(Lesson, ls.lesson_id)
            course = db.get(Course, lesson.course_id) if lesson else None
            if course and can_view_course(db, course, user):
                allowed = True
                break
    if not allowed:
        raise HTTPException(status_code=404, detail="Source passage not found.")
    return {"id": chunk.id, "document_id": chunk.document_id, "document_title": doc.title if doc else "Source",
            "document_type": doc.file_type if doc else "", "source_url": doc.source_url if doc else None,
            "label": chunk.label, "content": chunk.content, "locator": chunk.locator or {}, "chunk_index": chunk.chunk_index}
