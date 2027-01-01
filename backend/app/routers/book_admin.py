"""Admin interface for managing the book catalog and uploading licensed books."""
from __future__ import annotations

import base64
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import get_current_user
from ..models import Book, BookAdmin, User
from ..schemas import AdminBookUpdateBody, AdminMetadataBookBody
from ..services.books import (
    BookContentUnavailable, book_out, ensure_content, seed_books, slugify, store_uploaded_book, utcnow,
)
from ..services.books_catalog import BY_SLUG, is_adult_category, warnings_from_tags
from ..services.storage import delete_stored
from ..services.upload_validation import book_content_ok, image_content_ok

router = APIRouter(prefix="/books/admin", tags=["book admin"])

ALLOWED_BOOK_TYPES = {"epub", "pdf", "txt"}


def is_admin(db: Session, user: User) -> bool:
    if user.email.lower() in settings.admin_email_list:
        return True
    return db.get(BookAdmin, user.id) is not None


def admin_status(db: Session, user: User) -> dict:
    admins = db.scalar(select(func.count()).select_from(BookAdmin)) or 0
    claim_allowed = bool(settings.admin_claim_allowed and not settings.admin_email_list and admins == 0)
    return {
        "is_admin": is_admin(db, user),
        "claim_available": claim_allowed,
        "admin_emails_configured": bool(settings.admin_email_list),
        "message": ("Admin access is controlled by ADMIN_EMAILS." if settings.admin_email_list else
                    "No admin exists yet. The first signed-in user can claim admin access." if claim_allowed else
                    "Ask an existing admin to manage the catalog."),
    }


def require_admin(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> User:
    if not is_admin(db, user):
        raise HTTPException(status_code=403, detail="Admin access is required to manage books.")
    return user


@router.get("/status")
def status(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return admin_status(db, user)


@router.post("/claim")
def claim_admin(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if settings.admin_email_list:
        raise HTTPException(status_code=409, detail="Admin access is controlled by ADMIN_EMAILS on the server.")
    if not settings.admin_claim_allowed:
        raise HTTPException(status_code=403,
                            detail="First-user admin claim is disabled on this server. Set ADMIN_EMAILS to grant admin access.")
    admins = db.scalar(select(func.count()).select_from(BookAdmin)) or 0
    if db.get(BookAdmin, user.id) is None and admins > 0:
        raise HTTPException(status_code=403, detail="An admin already exists. Ask them to manage the catalog.")
    if db.get(BookAdmin, user.id) is None:
        db.add(BookAdmin(user_id=user.id))
        db.commit()
    return admin_status(db, user)


@router.get("/books")
def admin_list_books(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    books = db.scalars(select(Book).order_by(Book.created_at.desc()).limit(1000)).all()
    out = []
    for b in books:
        item = book_out(b, detail=True)
        item["file_stored"] = bool(b.file_path)
        item["download_url"] = b.download_url
        out.append(item)
    return {"books": out, "total": len(out)}


def _unique_slug(db: Session, base: str) -> str:
    slug = slugify(base)[:120] or "book"
    if not db.scalar(select(Book.id).where(Book.slug == slug)):
        return slug
    i = 2
    while db.scalar(select(Book.id).where(Book.slug == f"{slug}-{i}")):
        i += 1
    return f"{slug}-{i}"


def _tags_from_text(text: str | None) -> list[str]:
    return [t.strip()[:60] for t in (text or "").replace("\n", ",").split(",") if t.strip()][:12]


def _warnings_from_text(text: str | None, tags: list[str], adult: bool) -> list[str]:
    explicit = [w.strip()[:80] for w in (text or "").replace("\n", ",").split(",") if w.strip()][:8]
    derived = warnings_from_tags(tags, adult)
    return list(dict.fromkeys(explicit + derived))[:10]


@router.post("/books", status_code=201)
async def admin_upload_book(
    file: UploadFile = File(...),
    title: str = Form(...),
    author: str = Form(...),
    description: str = Form(default=""),
    category: str = Form(...),
    publication_year: str = Form(default=""),
    page_count: str = Form(default=""),
    language: str = Form(default="en"),
    rights_basis: str = Form(default=""),
    rights_confirmed: str = Form(default="false"),
    tags: str = Form(default=""),
    content_warnings: str = Form(default=""),
    is_adult: str = Form(default="false"),
    is_staff_pick: str = Form(default="false"),
    is_bestseller: str = Form(default="false"),
    is_hidden_gem: str = Form(default="false"),
    is_published: str = Form(default="true"),
    cover: UploadFile | None = File(default=None),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Upload an EPUB, PDF or TXT book that LearnSphere has distribution rights to host."""
    if category not in BY_SLUG:
        raise HTTPException(status_code=422, detail="Choose a valid category.")
    confirmed = str(rights_confirmed).strip().lower() in ("true", "1", "yes", "on")
    if not confirmed:
        raise HTTPException(status_code=422, detail="You must confirm that LearnSphere has the rights to host and distribute this file.")
    if len((rights_basis or "").strip()) < 5:
        raise HTTPException(status_code=422, detail="Describe the rights basis (for example: public domain, author permission, licensed edition).")
    if len(title.strip()) < 1 or len(author.strip()) < 1:
        raise HTTPException(status_code=422, detail="Title and author are required.")
    ext = Path(file.filename or "").suffix.lower().lstrip(".")
    if ext not in ALLOWED_BOOK_TYPES:
        raise HTTPException(status_code=415, detail="Upload an EPUB, PDF or TXT file.")
    data = await file.read()
    if not data:
        raise HTTPException(status_code=422, detail="The selected file is empty.")
    if len(data) > settings.max_book_upload_mb * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"Book file is larger than the {settings.max_book_upload_mb} MB limit.")
    if not book_content_ok(ext, data):
        raise HTTPException(status_code=415, detail=f"This file does not look like a valid .{ext} book file.")
    try:
        year = int(publication_year) if str(publication_year).strip() else None
        if year is not None and (year < 1 or year > 2100):
            raise ValueError
    except ValueError:
        raise HTTPException(status_code=422, detail="Publication year must be a number between 1 and 2100.")
    try:
        pages = int(page_count) if str(page_count).strip() else 0
    except ValueError:
        raise HTTPException(status_code=422, detail="Page count must be a number.")

    tag_list = _tags_from_text(tags)
    cat = BY_SLUG[category]
    adult = bool(cat["adult"] or str(is_adult).strip().lower() in ("true", "1", "yes", "on"))
    if adult and "18+" not in tag_list:
        tag_list = ["18+"] + tag_list
    cover_data = None
    if cover is not None and cover.filename:
        cover_bytes = await cover.read()
        if len(cover_bytes) > 1_500_000:
            raise HTTPException(status_code=413, detail="Cover image is larger than 1.5 MB.")
        ctype = cover.content_type or "image/jpeg"
        if not ctype.startswith("image/"):
            raise HTTPException(status_code=415, detail="Cover must be an image file.")
        if not image_content_ok(cover_bytes):
            raise HTTPException(status_code=415, detail="Cover must be a JPEG, PNG, GIF or WebP image.")
        cover_data = f"data:{ctype};base64," + base64.b64encode(cover_bytes).decode("ascii")

    book = Book(
        slug=_unique_slug(db, f"admin-{title}-{author}"), source="admin", source_id=None,
        title=title.strip()[:320], author=author.strip()[:220], description=description.strip()[:8000],
        category=category, publication_year=year, page_count=pages, language=(language or "en")[:10],
        cover_url=cover_data, source_url=None, download_url=None, format=ext, rights="licensed",
        rights_basis=rights_basis.strip()[:1000], can_host_full_text=True, content_status="remote",
        is_adult=adult, tags=tag_list, content_warnings=_warnings_from_text(content_warnings, tag_list, adult),
        is_staff_pick=str(is_staff_pick).lower() in ("true", "1", "yes", "on"),
        is_bestseller=str(is_bestseller).lower() in ("true", "1", "yes", "on"),
        is_hidden_gem=str(is_hidden_gem).lower() in ("true", "1", "yes", "on"),
        is_published=str(is_published).lower() in ("true", "1", "yes", "on"),
    )
    db.add(book)
    db.flush()
    try:
        store_uploaded_book(db, book, data)
    except BookContentUnavailable as exc:
        stored = book.file_path
        db.rollback()
        db.query(Book).filter(Book.id == book.id).delete()
        db.commit()
        delete_stored(stored)
        raise HTTPException(status_code=422, detail=f"The book could not be processed: {exc}") from exc
    except Exception as exc:
        stored = book.file_path
        db.rollback()
        db.query(Book).filter(Book.id == book.id).delete()
        db.commit()
        delete_stored(stored)
        raise HTTPException(status_code=500, detail=f"The book could not be processed: {type(exc).__name__}") from exc
    db.refresh(book)
    return book_out(book, detail=True)


@router.post("/books/metadata", status_code=201)
def admin_add_metadata_book(body: AdminMetadataBookBody, admin: User = Depends(require_admin),
                            db: Session = Depends(get_db)):
    if body.category not in BY_SLUG:
        raise HTTPException(status_code=422, detail="Choose a valid category.")
    cat = BY_SLUG[body.category]
    adult = bool(body.is_adult) if body.is_adult is not None else cat["adult"]
    adult = adult or cat["adult"]
    tag_list = [t.strip()[:60] for t in body.tags if t.strip()][:12]
    if adult and "18+" not in tag_list:
        tag_list = ["18+"] + tag_list
    book = Book(
        slug=_unique_slug(db, f"admin-{body.title}-{body.author}"), source="admin", source_id=None,
        title=body.title.strip()[:320], author=body.author.strip()[:220], description=body.description.strip()[:8000],
        category=body.category, publication_year=body.publication_year, page_count=body.page_count,
        language=(body.language or "en")[:10], cover_url=(body.cover_url or "").strip() or None,
        source_url=body.source_url, download_url=None, format="none", rights=body.rights or "external",
        rights_basis=("Metadata-only catalog entry. No hosted full text." if body.rights == "external"
                      else "Metadata entered by an admin with distribution rights on file."),
        can_host_full_text=False, content_status="none", is_adult=adult, tags=tag_list,
        content_warnings=list(dict.fromkeys([w.strip()[:80] for w in body.content_warnings if w.strip()] +
                                            warnings_from_tags(tag_list, adult)))[:10],
        is_staff_pick=body.is_staff_pick, is_bestseller=body.is_bestseller, is_hidden_gem=body.is_hidden_gem,
        is_published=body.is_published, borrow_url=body.borrow_url, purchase_url=body.purchase_url,
    )
    db.add(book)
    db.commit()
    db.refresh(book)
    return book_out(book, detail=True)


@router.patch("/books/{book_id}")
def admin_update_book(book_id: str, body: AdminBookUpdateBody, admin: User = Depends(require_admin),
                      db: Session = Depends(get_db)):
    book = db.get(Book, book_id)
    if not book:
        raise HTTPException(status_code=404, detail="Book not found.")
    data = body.model_dump(exclude_unset=True)
    if "category" in data and data["category"] not in BY_SLUG:
        raise HTTPException(status_code=422, detail="Choose a valid category.")
    for field in ("title", "author", "description", "category", "publication_year", "page_count", "language",
                  "cover_url", "source_url", "borrow_url", "purchase_url", "is_adult", "tags", "content_warnings",
                  "is_staff_pick", "is_bestseller", "is_hidden_gem", "is_published"):
        if field in data and data[field] is not None:
            value = data[field]
            if field in ("title", "author") and not str(value).strip():
                raise HTTPException(status_code=422, detail=f"{field.title()} cannot be empty.")
            if field in ("title", "author", "description", "cover_url", "source_url", "borrow_url", "purchase_url") and isinstance(value, str):
                value = value.strip()
            setattr(book, field, value)
    if is_adult_category(book.category) and not book.is_adult:
        book.is_adult = True
    if book.is_adult and "18+" not in (book.tags or []):
        book.tags = ["18+"] + (book.tags or [])
    if not book.content_warnings:
        book.content_warnings = warnings_from_tags(book.tags or [], bool(book.is_adult))
    book.updated_at = utcnow()
    db.commit()
    return book_out(book, detail=True)


@router.post("/books/{book_id}/cover")
async def admin_upload_cover(book_id: str, cover: UploadFile = File(...), admin: User = Depends(require_admin),
                             db: Session = Depends(get_db)):
    book = db.get(Book, book_id)
    if not book:
        raise HTTPException(status_code=404, detail="Book not found.")
    data = await cover.read()
    if not data or len(data) > 1_500_000:
        raise HTTPException(status_code=413, detail="Cover image must be between 1 byte and 1.5 MB.")
    ctype = cover.content_type or "image/jpeg"
    if not ctype.startswith("image/"):
        raise HTTPException(status_code=415, detail="Cover must be an image file.")
    if not image_content_ok(data):
        raise HTTPException(status_code=415, detail="Cover must be a JPEG, PNG, GIF or WebP image.")
    book.cover_url = f"data:{ctype};base64," + base64.b64encode(data).decode("ascii")
    book.updated_at = utcnow()
    db.commit()
    return book_out(book, detail=True)


@router.post("/books/{book_id}/reprocess")
def admin_reprocess_book(book_id: str, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    book = db.get(Book, book_id)
    if not book:
        raise HTTPException(status_code=404, detail="Book not found.")
    if not book.can_host_full_text:
        raise HTTPException(status_code=409, detail="This is a metadata-only entry. Upload a licensed EPUB, PDF or TXT to host full text.")
    book.content_status = "remote" if not book.file_path else book.content_status
    book.updated_at = utcnow()
    db.commit()
    try:
        ensure_content(db, book)
    except BookContentUnavailable as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    db.refresh(book)
    return book_out(book, detail=True)


@router.delete("/books/{book_id}")
def admin_delete_book(book_id: str, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    book = db.get(Book, book_id)
    if not book:
        raise HTTPException(status_code=404, detail="Book not found.")
    stored = book.file_path
    db.delete(book)
    db.commit()
    delete_stored(stored)
    return {"ok": True}


@router.post("/seed")
def admin_reseed(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    created = seed_books(db)
    return {"ok": True, "created": created}
