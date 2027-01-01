"""Digital book library: catalog, file ingestion, reading data and reader stats."""
from __future__ import annotations

import base64
import html as html_lib
import json
import logging
import re
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path

import httpx
from bs4 import BeautifulSoup
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import (
    Book, BookAdmin, BookChapter, BookChunk, BookHighlight, BookNote, BookReview, BookshelfItem, CollectionBook,
    ReadingActivity, ReadingCollection, ReadingProgress, ReaderProfile,
)
from .books_catalog import (
    BY_SLUG, SELF_HELP_SLUG, SELF_HELP_SUBCATEGORIES, category_name, guess_subcategory, is_adult_category, slugify,
    warnings_from_tags,
)
from .documents import chunk_units, clean_text
from .rag import cosine, lexical_score, local_embedding
from .storage import load_bytes, save_bytes

logger = logging.getLogger("learnsphere.books")

SEED_PATH = Path(__file__).resolve().parent / "data" / "books_seed.json"
SELFHELP_SEED_PATH = Path(__file__).resolve().parent / "data" / "selfhelp_seed.json"
SHELF_STATUSES = ("want_to_read", "reading", "finished", "abandoned")
USER_AGENT = "Mozilla/5.0 (compatible; LearnSphere/1.0; book reader)"
MAX_BOOK_CHARS = 4_000_000

EPUB_ALLOWED = {"h1", "h2", "h3", "h4", "p", "blockquote", "ul", "ol", "li", "em", "strong", "i", "b", "br",
                "hr", "pre", "code", "sup", "sub", "table", "thead", "tbody", "tr", "td", "th"}


class BookContentUnavailable(RuntimeError):
    pass


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def local_today() -> str:
    return datetime.now().date().isoformat()


# ---------------------------------------------------------------------------
# Reader profile, age gate and permissions
# ---------------------------------------------------------------------------

def get_reader_profile(db: Session, user_id: str) -> ReaderProfile:
    rp = db.get(ReaderProfile, user_id)
    if not rp:
        rp = ReaderProfile(user_id=user_id)
        db.add(rp)
        db.commit()
        db.refresh(rp)
    return rp


def adult_allowed(db: Session, user_id: str) -> bool:
    rp = db.get(ReaderProfile, user_id)
    return bool(rp and rp.adult_verified_at is not None and not rp.hide_adult)


def reader_profile_out(rp: ReaderProfile) -> dict:
    return {
        "adult_verified": rp.adult_verified_at is not None,
        "adult_verified_at": rp.adult_verified_at.isoformat() + "Z" if rp.adult_verified_at else None,
        "hide_adult": bool(rp.hide_adult),
        "adult_allowed": bool(rp.adult_verified_at is not None and not rp.hide_adult),
        "monthly_goal_minutes": rp.monthly_goal_minutes or 600,
        "monthly_goal_books": rp.monthly_goal_books or 2,
    }


def visible_book_filter(stmt, allowed_adult: bool):
    stmt = stmt.where(Book.is_published == True)  # noqa: E712
    if not allowed_adult:
        stmt = stmt.where(Book.is_adult == False)  # noqa: E712
    return stmt


def can_view_book(book: Book | None, allowed_adult: bool) -> bool:
    if not book or not book.is_published:
        return False
    if book.is_adult and not allowed_adult:
        return False
    return True


def resolve_book(db: Session, book_id: str, user_id: str) -> Book:
    book = db.get(Book, book_id)
    if not book or not can_view_book(book, adult_allowed(db, user_id)):
        raise LookupError("Book not found.")
    return book


# ---------------------------------------------------------------------------
# Seeding real catalog data
# ---------------------------------------------------------------------------

def _seed_key(title: str, author: str) -> tuple[str, str]:
    t = re.sub(r"[^a-z0-9 ]+", " ", (title or "").lower())
    t = re.sub(r"^(the|a|an) ", "", t.strip())
    t = re.sub(r"\s+", " ", t)[:100]
    a = (author or "").strip()
    a = a.split(",")[0] if "," in a else (a.split()[-1] if a else "")
    return t, re.sub(r"[^a-z]+", "", a.lower())


def seed_books(db: Session) -> int:
    existing_slugs = {s for (s,) in db.execute(select(Book.slug)).all()}
    existing_keys = {_seed_key(t, a) for t, a in db.execute(select(Book.title, Book.author)).all()}
    items: list[dict] = []
    for path in (SEED_PATH, SELFHELP_SEED_PATH):
        if not path.exists():
            continue
        try:
            items.extend(json.loads(path.read_text(encoding="utf-8")))
        except Exception:
            logger.exception("Could not read the book catalog seed file %s", path.name)
    now = utcnow()
    created = 0
    for i, item in enumerate(items):
        if item.get("slug") in existing_slugs:
            continue
        if _seed_key(item.get("title") or "", item.get("author") or "") in existing_keys:
            continue
        cat = item.get("category") or "classics"
        if cat not in BY_SLUG:
            continue
        tags = [str(t)[:80] for t in (item.get("tags") or [])][:12]
        adult = bool(item.get("is_adult")) or is_adult_category(cat)
        if adult and "18+" not in tags:
            tags.append("18+")
        host = bool(item.get("can_host_full_text"))
        subcategory = item.get("subcategory")
        if cat == SELF_HELP_SLUG and subcategory is None:
            subcategory = guess_subcategory(item.get("title") or "", tags) or "personal-development"
        book = Book(
            slug=item.get("slug") or slugify(f"{item.get('title')}-{item.get('source_id')}"),
            source=item.get("source") or "gutenberg",
            source_id=str(item.get("source_id") or "")[:80] or None,
            title=(item.get("title") or "Untitled")[:320],
            author=(item.get("author") or "Unknown author")[:220],
            description=item.get("description") or "",
            category=cat,
            subcategory=subcategory,
            publication_year=item.get("publication_year"),
            page_count=int(item.get("page_count") or 0),
            language=(item.get("language") or "en")[:10],
            cover_url=item.get("cover_url") or None,
            source_url=item.get("source_url"),
            download_url=item.get("download_url"),
            format=item.get("format") or "none",
            rights=item.get("rights") or "external",
            rights_basis=("Public domain. Source: Project Gutenberg." if item.get("rights") == "public_domain"
                          else "Metadata from Open Library. No hosted full text."),
            can_host_full_text=host,
            content_status="remote" if host else "none",
            is_adult=adult,
            tags=tags,
            content_warnings=warnings_from_tags(tags, adult),
            external_rating=item.get("external_rating"),
            external_rating_count=int(item.get("external_rating_count") or 0),
            is_staff_pick=bool(item.get("is_staff_pick")),
            is_bestseller=bool(item.get("is_bestseller")),
            is_hidden_gem=bool(item.get("is_hidden_gem")),
            is_published=True,
            open_library_key=item.get("open_library_key"),
            borrow_url=item.get("borrow_url"),
            purchase_url=item.get("purchase_url"),
            created_at=now - timedelta(minutes=i),
            updated_at=now - timedelta(minutes=i),
        )
        if not host:
            book.format = "none"
            book.download_url = None
        db.add(book)
        existing_slugs.add(book.slug)
        existing_keys.add(_seed_key(book.title, book.author))
        created += 1
    if created:
        db.commit()
        logger.info("Seeded %s books from the catalog file", created)
    return created


def backfill_subcategories(db: Session) -> int:
    """Give existing Self-help books a subcategory (real subjects from tags/title)."""
    rows = db.scalars(select(Book).where(Book.category == SELF_HELP_SLUG, Book.subcategory.is_(None))).all()
    for i, b in enumerate(rows):
        b.subcategory = guess_subcategory(b.title, b.tags or []) or "personal-development"
    if rows:
        db.commit()
    return len(rows)


def availability_of(book_or_status: Book | str, *, ebook_access: str | None = None,
                    can_download_public: bool = False) -> dict:
    """Return the honest availability label for a catalog book or an external result.

    Types: full_text (read in LearnSphere), public_domain_epub (public-domain EPUB/PDF link),
    borrow (borrow through an authorised provider) and metadata_only (metadata + external link).
    """
    if isinstance(book_or_status, Book):
        b = book_or_status
        if b.can_host_full_text:
            return {"type": "full_text", "label": "Full text available · read in app",
                    "short": "Read in app"}
        if (ebook_access or "").lower() in ("borrowable", "borrow"):
            return {"type": "borrow", "label": "Borrow via Open Library", "short": "Borrow"}
        return {"type": "metadata_only", "label": "Metadata only · external link", "short": "Metadata only"}
    status = (book_or_status or "").lower()
    if status == "full_text":
        return {"type": "full_text", "label": "Full text available · read in app", "short": "Read in app"}
    if status == "public_domain_epub":
        return {"type": "public_domain_epub", "label": "Public-domain EPUB/PDF available", "short": "Public-domain EPUB"}
    if status == "borrow":
        return {"type": "borrow", "label": "Borrow via an authorised provider", "short": "Borrow"}
    return {"type": "metadata_only", "label": "Metadata only · external link", "short": "Metadata only"}


def book_availability(book: Book) -> dict:
    if book.can_host_full_text:
        return availability_of("full_text")
    if book.source == "openlibrary" and (book.borrow_url or "").startswith("https://openlibrary.org"):
        # Only claim borrowing when Open Library lists a lendable copy (stored in tags as '_borrowable').
        if "_borrowable" in (book.tags or []):
            return availability_of("borrow")
    return availability_of("metadata_only")


# ---------------------------------------------------------------------------
# Serialization
# ---------------------------------------------------------------------------

def user_state(db: Session, user_id: str | None, book_ids: list[str]) -> tuple[dict, dict, dict]:
    """Return (shelf_by_book, progress_by_book, collections_by_book) for the user."""
    if not user_id or not book_ids:
        return {}, {}, {}
    shelf = {s.book_id: s for s in db.scalars(select(BookshelfItem).where(
        BookshelfItem.user_id == user_id, BookshelfItem.book_id.in_(book_ids))).all()}
    progress = {p.book_id: p for p in db.scalars(select(ReadingProgress).where(
        ReadingProgress.user_id == user_id, ReadingProgress.book_id.in_(book_ids))).all()}
    collections: dict[str, list[str]] = {}
    rows = db.execute(select(CollectionBook.book_id, CollectionBook.collection_id).where(
        CollectionBook.user_id == user_id, CollectionBook.book_id.in_(book_ids))).all()
    for bid, cid in rows:
        collections.setdefault(bid, []).append(cid)
    return shelf, progress, collections


def book_out(book: Book, *, shelf: BookshelfItem | None = None, progress: ReadingProgress | None = None,
             collections: list[str] | None = None, detail: bool = False) -> dict:
    effective_rating = book.rating_avg if (book.rating_count or 0) > 0 else book.external_rating
    data = {
        "id": book.id, "slug": book.slug, "title": book.title, "author": book.author,
        "description": book.description or "", "category": book.category, "category_name": category_name(book.category),
        "subcategory": book.subcategory, "availability": book_availability(book),
        "publication_year": book.publication_year, "page_count": book.page_count or 0, "language": book.language or "en",
        "cover_url": book.cover_url, "is_adult": bool(book.is_adult),
        "tags": [t for t in (book.tags or []) if not str(t).startswith("_")],
        "content_warnings": book.content_warnings or [],
        "source": book.source, "rights": book.rights, "format": book.format,
        "can_read_in_app": bool(book.can_host_full_text), "content_status": book.content_status,
        "reading_available": bool(book.can_host_full_text),
        "chapter_count": book.chapter_count or 0,
        "rating": round(float(book.rating_avg or 0), 2) if (book.rating_count or 0) > 0 else None,
        "rating_count": book.rating_count or 0,
        "external_rating": book.external_rating, "external_rating_count": book.external_rating_count or 0,
        "effective_rating": round(float(effective_rating), 2) if effective_rating else None,
        "is_staff_pick": bool(book.is_staff_pick), "is_bestseller": bool(book.is_bestseller),
        "is_hidden_gem": bool(book.is_hidden_gem), "is_published": bool(book.is_published),
        "source_url": book.source_url, "borrow_url": book.borrow_url, "purchase_url": book.purchase_url,
        "open_library_key": book.open_library_key,
        "created_at": book.created_at.isoformat() + "Z" if book.created_at else None,
        "shelf_status": shelf.status if shelf else None,
        "is_favourite": bool(shelf.is_favourite) if shelf else False,
        "progress_percent": round(float(progress.progress_percent or 0), 1) if progress else 0.0,
        "current_chapter_id": progress.current_chapter_id if progress else None,
        "current_page": progress.current_page if progress else None,
        "collection_ids": collections or [],
    }
    if detail:
        data["toc"] = book.toc or []
        data["rights_basis"] = book.rights_basis or ""
        data["view_count"] = book.view_count or 0
        data["read_count"] = book.read_count or 0
        data["added_count"] = book.added_count or 0
    return data


def book_card(book: Book, shelf_map: dict, progress_map: dict, coll_map: dict, *, detail: bool = False) -> dict:
    return book_out(book, shelf=shelf_map.get(book.id), progress=progress_map.get(book.id),
                    collections=coll_map.get(book.id), detail=detail)


def books_out(db: Session, user_id: str | None, books: list[Book], *, detail: bool = False) -> list[dict]:
    ids = [b.id for b in books]
    shelf, progress, coll = user_state(db, user_id, ids)
    return [book_card(b, shelf, progress, coll, detail=detail) for b in books]


def refresh_rating(db: Session, book: Book) -> None:
    avg, cnt = db.execute(select(func.avg(BookReview.rating), func.count(BookReview.id))
                          .where(BookReview.book_id == book.id)).one()
    book.rating_avg = round(float(avg or 0), 2)
    book.rating_count = int(cnt or 0)


# ---------------------------------------------------------------------------
# File ingestion: EPUB, PDF, TXT -> chapters + chunks
# ---------------------------------------------------------------------------

def _sanitize_html(raw: bytes | str) -> tuple[str, str]:
    """Return (safe_html, plain_text) from an EPUB document."""
    soup = BeautifulSoup(raw, "html.parser")
    for tag in soup(["script", "style", "nav", "head", "svg", "img", "figure", "iframe", "audio", "video",
                     "object", "form", "button", "input", "select", "textarea", "noscript"]):
        tag.decompose()
    body = soup.body or soup
    for tag in list(body.find_all(True)):
        name = tag.name.lower() if tag.name else ""
        if name in ("div", "span", "section", "article", "main", "header", "footer", "aside"):
            tag.unwrap()
            continue
        if name not in EPUB_ALLOWED:
            tag.unwrap()
            continue
        tag.attrs = {}
    parts = []
    for child in body.children:
        if getattr(child, "name", None):
            parts.append(str(child))
        elif str(child).strip():
            parts.append("<p>" + html_lib.escape(str(child).strip()) + "</p>")
    safe = clean_html_fragment("".join(parts))
    text = clean_text(body.get_text("\n"))
    return safe, text


def clean_html_fragment(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    # Drop empty paragraphs and collapse excessive breaks.
    for p in soup.find_all(["p", "li", "h1", "h2", "h3", "h4", "blockquote"]):
        if not p.get_text(strip=True) and not p.find(["br", "hr"]):
            p.decompose()
    return str(soup)


def strip_gutenberg_license(text: str) -> str:
    if not text:
        return text
    marker = re.search(r"\*{3}\s*END OF THE PROJECT GUTENBERG EBOOK", text, re.IGNORECASE)
    if marker:
        text = text[:marker.start()]
    start = re.search(r"\*{3}\s*START OF THE PROJECT GUTENBERG EBOOK[^\n]*\n", text, re.IGNORECASE)
    if start:
        text = text[start.end():]
    # Remove the common "START OF THE PROJECT GUTENBERG EBOOK" header block remnants.
    return text.strip()


def parse_epub_book(data: bytes) -> list[dict]:
    from ebooklib import ITEM_DOCUMENT, epub
    bk = epub.read_epub(BytesIO(data))
    toc_titles: dict[str, str] = {}

    def walk(items):
        for it in items or []:
            if isinstance(it, (tuple, list)):
                section = it[0]
                href = getattr(section, "href", "") or ""
                if href:
                    toc_titles[href.split("#")[0]] = (getattr(section, "title", "") or "").strip()
                if len(it) > 1:
                    walk(it[1])
            else:
                href = getattr(it, "href", "") or ""
                if href:
                    toc_titles[href.split("#")[0]] = (getattr(it, "title", "") or "").strip()
    try:
        walk(bk.toc)
    except Exception:
        pass
    by_id = {}
    items = list(bk.get_items_of_type(ITEM_DOCUMENT))
    for it in items:
        by_id[it.id] = it
    ordered = []
    for entry in bk.spine or []:
        idref = entry[0] if isinstance(entry, (tuple, list)) else entry
        if idref in by_id and by_id[idref] not in ordered:
            ordered.append(by_id[idref])
    for it in items:
        if it not in ordered:
            ordered.append(it)
    chapters = []
    for it in ordered:
        raw = it.get_content()
        title = ""
        try:
            peek = BeautifulSoup(raw, "html.parser")
            h = peek.find(["h1", "h2", "h3"])
            title = h.get_text(" ", strip=True) if h else ""
            if not title and peek.title:
                title = peek.title.get_text(" ", strip=True)
        except Exception:
            pass
        safe, text = _sanitize_html(raw)
        name = getattr(it, "file_name", None) or (it.get_name() if hasattr(it, "get_name") else "") or ""
        toc_name = toc_titles.get(name, "") or toc_titles.get(name.split("/")[-1], "")
        title = (toc_name or title or "").strip()[:300]
        if len(text) < 30 and "<img" not in safe:
            continue
        chapters.append({"kind": "chapter", "title": title or f"Chapter {len(chapters) + 1}", "html": safe,
                         "text": text, "page_number": None})
    if not chapters:
        raise BookContentUnavailable("No readable chapters were found in this EPUB file.")
    return chapters


def parse_pdf_book(data: bytes) -> tuple[list[dict], list[dict]]:
    import fitz
    doc = fitz.open(stream=data, filetype="pdf")
    chapters = []
    for i, page in enumerate(doc):
        text = clean_text(page.get_text("text"))
        chapters.append({"kind": "page", "title": f"Page {i + 1}", "html": None, "text": text,
                         "page_number": i + 1})
    toc = []
    try:
        for level, title, page in doc.get_toc(simple=True) or []:
            toc.append({"title": str(title or "")[:300], "page": int(page), "level": int(level)})
    except Exception:
        toc = []
    page_count = doc.page_count
    doc.close()
    if not any(len(c["text"]) > 5 for c in chapters):
        raise BookContentUnavailable("This PDF has no selectable text. It needs OCR before LearnSphere can read it.")
    return chapters, toc or [{"title": f"Page {i + 1}", "page": i + 1, "level": 1} for i in range(1, page_count + 1)]


def parse_txt_book(data: bytes) -> list[dict]:
    text = clean_text(data.decode("utf-8", errors="replace"))
    if len(text) < 20:
        raise BookContentUnavailable("This text file is empty.")
    heading_re = re.compile(r"(?m)^[ \t]*((?:CHAPTER|Chapter|PART|Part|BOOK|Book|SECTION|Section)\b[^\n]{0,90})$")
    matches = list(heading_re.finditer(text))
    sections: list[tuple[str, str]] = []
    if len(matches) >= 2:
        pre = text[:matches[0].start()].strip()
        if len(pre) > 200:
            sections.append(("Opening", pre))
        for i, m in enumerate(matches):
            end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
            body = text[m.end():end].strip()
            if len(body) > 40:
                sections.append((m.group(1).strip()[:120], body))
    if not sections:
        words = text.split()
        step = 1800
        for i in range(0, len(words), step):
            sections.append((f"Part {i // step + 1}", " ".join(words[i:i + step])))
    out = []
    for title, body in sections:
        paras = [p.strip() for p in re.split(r"\n{2,}", body) if p.strip()]
        if not paras:
            paras = [body]
        html = "".join("<p>" + html_lib.escape(p).replace("\n", "<br/>") + "</p>" for p in paras)
        out.append({"kind": "chapter", "title": title, "html": html, "text": clean_text(body), "page_number": None})
    if not out:
        raise BookContentUnavailable("No readable text was found in this file.")
    return out


def _ingest_bytes(db: Session, book: Book, data: bytes) -> None:
    fmt = (book.format or "").lower()
    if fmt == "epub":
        chapters = parse_epub_book(data)
        toc = [{"title": c["title"], "position": i} for i, c in enumerate(chapters)]
        page_count = len(chapters)
    elif fmt == "pdf":
        chapters, toc = parse_pdf_book(data)
        page_count = len(chapters)
    elif fmt in ("txt", "text", "md"):
        chapters = parse_txt_book(data)
        toc = [{"title": c["title"], "position": i} for i, c in enumerate(chapters)]
        page_count = len(chapters)
        fmt = "txt"
        book.format = "txt"
    else:
        raise BookContentUnavailable("Unsupported book format. Use EPUB, PDF or TXT.")
    if book.source == "gutenberg":
        for c in chapters:
            c["text"] = strip_gutenberg_license(c["text"])
            if c.get("html"):
                c["html"] = clean_html_fragment(c["html"])
    # Replace any previous content.
    for old in list(book.chapters):
        db.delete(old)
    db.flush()

    total_chars = 0
    chunk_pos = 0
    stored_chapters: list[BookChapter] = []
    for pos, c in enumerate(chapters):
        text = c["text"]
        if total_chars + len(text) > MAX_BOOK_CHARS:
            text = text[: max(0, MAX_BOOK_CHARS - total_chars)]
            if not text:
                break
        chapter = BookChapter(book_id=book.id, position=pos, kind=c["kind"], title=c["title"][:400],
                              html=c.get("html"), text=text, page_number=c.get("page_number"),
                              char_count=len(text))
        db.add(chapter)
        db.flush()
        stored_chapters.append(chapter)
        total_chars += len(text)
        units = [{"text": text, "label": f"{c['title']}"[:280], "locator": {"chapter": pos + 1, "title": c["title"]},
                  "page_number": c.get("page_number"), "section": c["title"]}]
        pieces = chunk_units(units, max_chars=1100, overlap=120)
        for piece in pieces:
            db.add(BookChunk(book_id=book.id, chapter_id=chapter.id, position=chunk_pos,
                             content=piece["content"], label=piece["label"], chapter_title=c["title"][:400],
                             page_number=c.get("page_number"), embedding=local_embedding(piece["content"])))
            chunk_pos += 1
    # Fix TOC chapter references with real ids for EPUB/TXT.
    if fmt in ("epub", "txt"):
        book.toc = [{"title": ch.title, "chapter_id": ch.id, "position": ch.position} for ch in stored_chapters]
    else:
        book.toc = [{"title": t.get("title") or f"Page {t.get('page')}", "page": t.get("page"), "level": t.get("level", 1)}
                    for t in toc]
    book.chapter_count = len(stored_chapters)
    book.chunk_count = chunk_pos
    book.page_count = page_count or book.page_count or len(stored_chapters)
    book.content_status = "ready"
    book.updated_at = utcnow()
    db.commit()


def ensure_content(db: Session, book: Book) -> None:
    """Download (public-domain sources) and parse the book into chapters and chunks."""
    if book.content_status == "ready" and (book.chapter_count or 0) > 0:
        return
    if not book.can_host_full_text:
        raise BookContentUnavailable(
            "LearnSphere does not host the full text of this copyrighted book. Use the Open Library or bookstore links to borrow or buy a legal copy.")
    data: bytes | None = None
    try:
        if book.file_path:
            data = load_bytes(book.file_path)
        elif book.download_url:
            r = httpx.get(book.download_url, follow_redirects=True, timeout=90, headers={"User-Agent": USER_AGENT})
            r.raise_for_status()
            data = r.content
            if book.format == "none":
                ctype = (r.headers.get("content-type") or "").lower()
                if "pdf" in ctype:
                    book.format = "pdf"
                elif "epub" in ctype or "zip" in ctype:
                    book.format = "epub"
                else:
                    book.format = "txt"
            ext = book.format if book.format in ("epub", "pdf", "txt") else "epub"
            book.file_path = save_bytes(f"book-{book.id}.{ext}", data)
            db.commit()
    except BookContentUnavailable:
        raise
    except Exception as exc:
        logger.exception("Could not download book %s", book.id)
        raise BookContentUnavailable(f"Could not download this book from its source right now ({type(exc).__name__}). Try again later.") from exc
    if not data:
        raise BookContentUnavailable("No book file is available for this title.")
    _ingest_bytes(db, book, data)


def store_uploaded_book(db: Session, book: Book, data: bytes) -> None:
    """Store and parse an admin-uploaded EPUB/PDF/TXT file."""
    ext = (book.format or "epub").lower()
    book.file_path = save_bytes(f"book-{book.id}.{ext}", data)
    db.commit()
    _ingest_bytes(db, book, data)


def book_file_bytes(book: Book) -> bytes:
    if not book.file_path:
        raise BookContentUnavailable("No file is stored for this book.")
    return load_bytes(book.file_path)


# ---------------------------------------------------------------------------
# Reading chunks and retrieval for the AI assistant
# ---------------------------------------------------------------------------

class BookVirtualChunk:
    """Read-only chunk stand-in for the quiz/flashcard builders."""

    def __init__(self, label: str, content: str, *, chunk_id: str | None = None, page_number: int | None = None):
        self.id = None
        self.document_id = None
        self.label = label
        self.content = content
        self.locator = {"page": page_number} if page_number else {}


def chunks_for_book(db: Session, book: Book, *, chapter_id: str | None = None, limit: int = 60) -> list[BookVirtualChunk]:
    stmt = select(BookChunk).where(BookChunk.book_id == book.id)
    if chapter_id:
        stmt = stmt.where(BookChunk.chapter_id == chapter_id)
    rows = db.scalars(stmt.order_by(BookChunk.position).limit(limit)).all()
    return [BookVirtualChunk(r.label or book.title, r.content, chunk_id=r.id, page_number=r.page_number) for r in rows]


def retrieve_book_hits(db: Session, book: Book, query: str, *, chapter_id: str | None = None,
                       limit: int = 6, min_score: float = 0.03) -> list[dict]:
    stmt = select(BookChunk).where(BookChunk.book_id == book.id)
    if chapter_id:
        stmt = stmt.where(BookChunk.chapter_id == chapter_id)
    rows = db.scalars(stmt.order_by(BookChunk.position).limit(4000)).all()
    if not rows:
        return []
    qvec = local_embedding(query)
    scored = []
    for ch in rows:
        sem = max(0.0, cosine(qvec, ch.embedding)) if ch.embedding is not None else 0.0
        lex = lexical_score(query, ch.content)
        score = 0.62 * sem + 0.38 * min(1.0, lex / 2.0)
        # Phrase boost
        qterms = [t for t in re.findall(r"\w+", (query or "").lower()) if len(t) >= 4][:8]
        if len(qterms) >= 2 and " ".join(qterms) in " ".join(re.findall(r"\w+", ch.content.lower())):
            score += 0.08
        if score >= min_score or not chapter_id:
            scored.append((score, ch))
    scored.sort(key=lambda x: -x[0])
    return [{"chunk": ch, "score": round(s, 4)} for s, ch in scored[:limit]]


def chapter_text(db: Session, book: Book, chapter_id: str | None) -> tuple[str, str]:
    """Return (title, text) for a chapter or the whole book (clipped)."""
    if chapter_id:
        ch = db.get(BookChapter, chapter_id)
        if not ch or ch.book_id != book.id:
            raise LookupError("Chapter not found in this book.")
        return ch.title, ch.text or ""
    chapters = db.scalars(select(BookChapter).where(BookChapter.book_id == book.id)
                          .order_by(BookChapter.position)).all()
    text = "\n\n".join(f"{c.title}\n{c.text}" for c in chapters if c.text)
    return book.title, text[:24000]


def book_search(db: Session, book: Book, query: str, limit: int = 30) -> list[dict]:
    q = (query or "").strip()
    if len(q) < 2:
        return []
    terms = [t for t in re.findall(r"[A-Za-z0-9']+", q.lower()) if len(t) >= 2]
    if not terms:
        return []
    chapters = db.scalars(select(BookChapter).where(BookChapter.book_id == book.id)
                          .order_by(BookChapter.position)).all()
    results = []
    pattern = re.compile(re.escape(q), re.IGNORECASE)
    for ch in chapters:
        text = ch.text or ""
        positions = [m.start() for m in pattern.finditer(text)]
        if not positions:
            positions = []
            low = text.lower()
            for t in terms:
                idx = low.find(t)
                if idx >= 0:
                    positions.append(idx)
                    break
        if not positions:
            continue
        for idx in positions[:4]:
            start = max(0, idx - 90)
            end = min(len(text), idx + len(q) + 150)
            snippet = re.sub(r"\s+", " ", text[start:end]).strip()
            results.append({
                "chapter_id": ch.id, "chapter_position": ch.position, "chapter_title": ch.title,
                "page_number": ch.page_number, "snippet": ("…" if start > 0 else "") + snippet + ("…" if end < len(text) else ""),
                "offset": idx,
            })
            if len(results) >= limit:
                return results
    return results


# ---------------------------------------------------------------------------
# Shelf, collections and progress helpers
# ---------------------------------------------------------------------------

def get_shelf_item(db: Session, user_id: str, book_id: str) -> BookshelfItem | None:
    return db.scalar(select(BookshelfItem).where(BookshelfItem.user_id == user_id, BookshelfItem.book_id == book_id))


def upsert_shelf(db: Session, user_id: str, book: Book, *, status: str | None = None,
                 is_favourite: bool | None = None) -> BookshelfItem:
    item = get_shelf_item(db, user_id, book.id)
    if not item:
        item = BookshelfItem(user_id=user_id, book_id=book.id, status="want_to_read", is_favourite=False)
        db.add(item)
        book.added_count = (book.added_count or 0) + 1
    if status is not None:
        if status not in SHELF_STATUSES:
            raise ValueError("Unknown shelf status.")
        item.status = status
        if status == "finished":
            prog = get_progress(db, user_id, book.id)
            if not prog:
                prog = ReadingProgress(user_id=user_id, book_id=book.id)
                db.add(prog)
            prog.progress_percent = 100.0
            prog.finished_at = prog.finished_at or utcnow()
            if not prog.last_read_at:
                prog.last_read_at = utcnow()
        elif status == "reading":
            prog = get_progress(db, user_id, book.id)
            if not prog:
                prog = ReadingProgress(user_id=user_id, book_id=book.id, started_at=utcnow(), last_read_at=utcnow())
                db.add(prog)
            prog.finished_at = None
    if is_favourite is not None:
        item.is_favourite = bool(is_favourite)
    item.updated_at = utcnow()
    return item


def get_progress(db: Session, user_id: str, book_id: str) -> ReadingProgress | None:
    return db.scalar(select(ReadingProgress).where(ReadingProgress.user_id == user_id,
                                                   ReadingProgress.book_id == book_id))


def record_reading_activity(db: Session, user_id: str, book_id: str, seconds: float, pages: float) -> None:
    seconds = int(round(max(0.0, min(float(seconds or 0), 3600.0))))
    pages = round(max(0.0, min(float(pages or 0), 500.0)), 2)
    if seconds <= 0 and pages <= 0:
        return
    day = local_today()
    row = db.scalar(select(ReadingActivity).where(ReadingActivity.user_id == user_id,
                                                  ReadingActivity.book_id == book_id,
                                                  ReadingActivity.day == day))
    if row:
        row.seconds = (row.seconds or 0) + seconds
        row.pages = round(float(row.pages or 0) + pages, 2)
    else:
        db.add(ReadingActivity(user_id=user_id, book_id=book_id, day=day, seconds=seconds, pages=pages))


def reading_streak(days: set[str]) -> int:
    if not days:
        return 0
    today = datetime.now().date()
    start = today if today.isoformat() in days else today - timedelta(days=1)
    if start.isoformat() not in days:
        return 0
    streak = 0
    cur = start
    while cur.isoformat() in days:
        streak += 1
        cur = cur - timedelta(days=1)
    return streak


def reading_stats(db: Session, user_id: str) -> dict:
    rp = get_reader_profile(db, user_id)
    shelf_rows = db.scalars(select(BookshelfItem).where(BookshelfItem.user_id == user_id)).all()
    finished = sum(1 for s in shelf_rows if s.status == "finished")
    progs = db.scalars(select(ReadingProgress).where(ReadingProgress.user_id == user_id)).all()
    total_seconds = sum(int(p.seconds_read or 0) for p in progs)
    pages_read = round(sum(float(p.pages_read or 0) for p in progs), 1)
    # A finished book with no page data still counts its pages once.
    for s in shelf_rows:
        if s.status == "finished":
            p = next((x for x in progs if x.book_id == s.book_id), None)
            if p and (p.pages_read or 0) <= 0:
                b = db.get(Book, s.book_id)
                if b and (b.page_count or 0) > 0:
                    pages_read = round(pages_read + b.page_count, 1)
    days = {d for (d,) in db.execute(select(ReadingActivity.day).where(ReadingActivity.user_id == user_id)
                                     .distinct()).all()}
    month = datetime.now().strftime("%Y-%m")
    month_rows = db.scalars(select(ReadingActivity).where(ReadingActivity.user_id == user_id,
                                                          ReadingActivity.day.like(f"{month}-%"))).all()
    month_seconds = sum(int(r.seconds or 0) for r in month_rows)
    month_minutes = round(month_seconds / 60)
    books_this_month = sum(1 for s in shelf_rows if s.status == "finished" and s.updated_at and
                           s.updated_at.strftime("%Y-%m") == month)
    goal = rp.monthly_goal_minutes or 600
    goal_books = rp.monthly_goal_books or 2
    return {
        "total_books_read": finished,
        "pages_read": pages_read,
        "reading_streak": reading_streak(days),
        "reading_minutes": round(total_seconds / 60),
        "reading_seconds": total_seconds,
        "month_minutes": month_minutes,
        "month_books_finished": books_this_month,
        "monthly_goal_minutes": goal,
        "monthly_goal_books": goal_books,
        "monthly_goal_percent": min(100, round(100 * month_minutes / goal)) if goal else 0,
        "monthly_books_percent": min(100, round(100 * books_this_month / goal_books)) if goal_books else 0,
        "active_days_this_month": len({r.day for r in month_rows}),
    }


def collection_out(db: Session, coll: ReadingCollection, user_id: str, *, with_books: bool = False) -> dict:
    book_ids = [c for (c,) in db.execute(select(CollectionBook.book_id)
                                         .where(CollectionBook.collection_id == coll.id)).all()]
    data = {
        "id": coll.id, "name": coll.name, "description": coll.description or "",
        "book_count": len(book_ids),
        "created_at": coll.created_at.isoformat() + "Z" if coll.created_at else None,
    }
    if with_books:
        books = db.scalars(select(Book).where(Book.id.in_(book_ids))).all() if book_ids else []
        books = [b for b in books if can_view_book(b, adult_allowed(db, user_id))]
        data["books"] = books_out(db, user_id, books)
    return data


# ---------------------------------------------------------------------------
# Open Library metadata import (copyrighted books, no hosted text)
# ---------------------------------------------------------------------------

def import_openlibrary_book(db: Session, work_key: str, category: str) -> Book:
    """Create (or return) a metadata-only catalog entry from Open Library."""
    key = work_key.strip()
    if key.startswith("http"):
        key = key.split("openlibrary.org", 1)[-1]
    if not key.startswith("/works/"):
        raise ValueError("Use an Open Library work key like /works/OL123W.")
    existing = db.scalar(select(Book).where(Book.open_library_key == key))
    if existing:
        return existing
    headers = {"User-Agent": USER_AGENT}
    try:
        w = httpx.get(f"https://openlibrary.org{key}.json", timeout=25, headers=headers, follow_redirects=True)
        w.raise_for_status()
        work = w.json()
    except Exception as exc:
        raise BookContentUnavailable(f"Could not read this work from Open Library ({type(exc).__name__}).") from exc
    title = str(work.get("title") or "").strip()
    if not title:
        raise BookContentUnavailable("Open Library returned no title for this work.")
    author = "Unknown author"
    try:
        contribs = work.get("authors") or []
        if contribs:
            akey = None
            if isinstance(contribs[0], dict):
                a = contribs[0].get("author") or {}
                akey = a.get("key") if isinstance(a, dict) else None
                if not akey and isinstance(contribs[0].get("key"), str):
                    akey = contribs[0]["key"]
            if akey:
                ar = httpx.get(f"https://openlibrary.org{akey}.json", timeout=20, headers=headers, follow_redirects=True)
                if ar.status_code == 200:
                    author = str(ar.json().get("name") or author)[:200]
    except Exception:
        pass
    year = None
    m = re.search(r"(\d{4})", str(work.get("first_publish_date") or ""))
    if m:
        year = int(m.group(1))
    pages = 0
    cover_id = None
    try:
        ed = httpx.get(f"https://openlibrary.org{key}/editions.json?limit=20", timeout=25, headers=headers,
                       follow_redirects=True)
        if ed.status_code == 200:
            entries = ed.json().get("entries") or []
            for e in entries:
                if not pages and e.get("number_of_pages"):
                    pages = int(e["number_of_pages"])
                if not year:
                    mm = re.search(r"(\d{4})", str(e.get("publish_date") or ""))
                    if mm:
                        year = int(mm.group(1))
                if not cover_id and e.get("covers"):
                    cover_id = e["covers"][0]
            if not cover_id and entries:
                cover_id = None
    except Exception:
        pass
    if not cover_id and work.get("covers"):
        cover_id = work["covers"][0]
    desc = work.get("description")
    if isinstance(desc, dict):
        desc = desc.get("value")
    desc = str(desc or "").strip()
    subjects = [str(s) for s in (work.get("subjects") or [])][:8]
    if not desc:
        desc = f"First published in {year}. " if year else ""
        desc += ("Topics include " + "; ".join(subjects[:4]).lower() + ". " if subjects else "")
    desc += (" " if desc else "") + ("Metadata and cover from Open Library. LearnSphere does not host the full text of this copyrighted book. Use the Open Library or bookstore links to borrow or buy a legal copy.")
    adult = is_adult_category(category)
    tags = [s[:60] for s in subjects[:5]]
    if adult:
        tags.insert(0, "18+")
    source_id = key.replace("/works/", "")
    slug = ("ol-" + source_id.lower())[:160]
    if db.scalar(select(Book).where(Book.slug == slug)):
        slug = slugify(f"ol-{source_id}-{title}")[:150]
    cover = f"https://covers.openlibrary.org/b/id/{cover_id}-L.jpg" if cover_id else None
    book = Book(
        slug=slug, source="openlibrary", source_id=source_id, title=title[:320], author=author,
        description=desc[:4000], category=category, publication_year=year, page_count=pages, language="en",
        cover_url=cover, source_url=f"https://openlibrary.org{key}", download_url=None, format="none",
        rights="external", rights_basis="Metadata from Open Library. No hosted full text.",
        can_host_full_text=False, content_status="none", is_adult=adult, tags=tags,
        content_warnings=warnings_from_tags(tags, adult), is_published=True, open_library_key=key,
        borrow_url=f"https://openlibrary.org{key}",
        purchase_url="https://bookshop.org/search?keywords=" +
                     quote_plus(f"{title} {author}"),
    )
    db.add(book)
    db.commit()
    db.refresh(book)
    return book


def import_gutenberg_book(db: Session, gutenberg_id: int, category: str = SELF_HELP_SLUG,
                          subcategory: str | None = None) -> Book:
    """Add a real Project Gutenberg book with a verified public-domain EPUB link."""
    if gutenberg_id <= 0:
        raise ValueError("Use a real Project Gutenberg ebook number.")
    slug = f"gutenberg-{gutenberg_id}"
    existing = db.scalar(select(Book).where(Book.slug == slug))
    if existing:
        return existing
    if category not in BY_SLUG:
        raise ValueError("Unknown book category.")
    headers = {"User-Agent": USER_AGENT}
    try:
        page = httpx.get(f"https://www.gutenberg.org/ebooks/{gutenberg_id}", timeout=25, headers=headers,
                         follow_redirects=True)
        page.raise_for_status()
        html_text = page.text
        dl = None
        for url in (f"https://www.gutenberg.org/ebooks/{gutenberg_id}.epub3.images",
                    f"https://www.gutenberg.org/ebooks/{gutenberg_id}.epub.images"):
            h = httpx.head(url, timeout=20, headers=headers, follow_redirects=True)
            if h.status_code == 200:
                dl = url
                break
        if not dl:
            raise BookContentUnavailable("This Project Gutenberg book has no EPUB edition.")
    except BookContentUnavailable:
        raise
    except Exception as exc:
        raise BookContentUnavailable(f"Could not read this book from Project Gutenberg ({type(exc).__name__}).") from exc
    title = ""
    author = "Unknown author"
    description = ""
    cover = None
    for pat in (r'<meta name="title" content="([^"]+)"', r'<title>([^<]+?)</title>'):
        m = re.search(pat, html_text)
        if m:
            raw = m.group(1).strip()
            raw = re.sub(r"\s*\|\s*Project Gutenberg\s*$", "", raw)
            if " by " in raw:
                title, author = [x.strip() for x in raw.rsplit(" by ", 1)]
            else:
                title = raw
            break
    if not title:
        raise BookContentUnavailable("Project Gutenberg returned no title for this book.")
    m = re.search(r'<meta name="description" content="([^"]+)"', html_text)
    if m:
        description = m.group(1).strip()
    m = re.search(r'<meta name="twitter:image" content="([^"]+)"', html_text)
    if m:
        cover = m.group(1).strip()
    subs = [s[:60] for s in (description.split("Subjects:")[-1].split(";") if "Subjects:" in description else [])][:4]
    tags = ["self-help"] if category == SELF_HELP_SLUG else []
    sub = subcategory if (subcategory in {s["slug"] for s in SELF_HELP_SUBCATEGORIES}) else None
    if category == SELF_HELP_SLUG and not sub:
        sub = guess_subcategory(title, tags + subs) or "self-improvement"
    book = Book(
        slug=slug, source="gutenberg", source_id=str(gutenberg_id), title=title[:320], author=author[:220],
        description=(description or "A public-domain edition from Project Gutenberg.")[:1600],
        category=category, subcategory=sub, publication_year=None, page_count=0, language="en",
        cover_url=cover, source_url=f"https://www.gutenberg.org/ebooks/{gutenberg_id}", download_url=dl,
        format="epub", rights="public_domain", rights_basis="Public domain. Source: Project Gutenberg.",
        can_host_full_text=True, content_status="remote", is_adult=is_adult_category(category),
        tags=tags, content_warnings=warnings_from_tags(tags, False), is_published=True,
    )
    db.add(book)
    db.commit()
    db.refresh(book)
    return book


def quote_plus(text: str) -> str:
    from urllib.parse import quote_plus as qp
    return qp(text)


def openlibrary_cover_from_doc(doc: dict) -> str | None:
    cid = doc.get("cover_i")
    return f"https://covers.openlibrary.org/b/id/{cid}-L.jpg" if cid else None
