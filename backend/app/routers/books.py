"""Digital book library API: discovery, reading, bookshelf, notes and AI assistant."""
from __future__ import annotations

from datetime import datetime, timedelta
from urllib.parse import quote_plus

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..models import (
    Book, BookChapter, BookHighlight, BookNote, BookReview, BookBookmark, BookshelfItem, CollectionBook,
    Profile, ReadingCollection, ReadingProgress, User,
)
from ..schemas import (
    AgeVerifyBody, BookAskBody, BookBookmarkBody, BookDiscussionBody, BookExplainBody, BookHighlightBody,
    BookHighlightUpdateBody, BookNoteBody, BookNoteUpdateBody, BookProgressBody, BookRecommendBody, BookReviewBody,
    BookShelfBody, BookStudyBody, BookSummarizeBody, CollectionBody, CollectionBookBody, OpenLibraryImportBody,
    ReaderProfileBody,
)
from ..services import book_ai
from ..services.books import (
    BookContentUnavailable, SHELF_STATUSES, adult_allowed, book_card, book_file_bytes, book_out, book_search,
    books_out, can_view_book, chunks_for_book, collection_out, ensure_content, get_reader_profile, get_shelf_item,
    import_gutenberg_book, import_openlibrary_book, reader_profile_out, reading_stats, record_reading_activity,
    refresh_rating, resolve_book, upsert_shelf, user_state, utcnow, visible_book_filter,
)
from ..services.books_catalog import (
    BY_SLUG, CATEGORIES, SELF_HELP_SLUG, SELF_HELP_SUBCATEGORIES, SUB_BY_SLUG, category_name, is_adult_category,
    warnings_from_tags,
)
from ..services.book_discovery import dedupe_key, live_search
from ..services.rag import local_embedding  # noqa: F401  (kept for future ranking extensions)
from ..services.storage import delete_stored

router = APIRouter(prefix="/books", tags=["books"])

SORTS = {"relevance", "popular", "rating", "newest", "title", "year"}


def _cat_or_400(slug: str) -> dict:
    cat = BY_SLUG.get(slug)
    if not cat:
        raise HTTPException(status_code=422, detail="Unknown book category.")
    return cat


def _validate_chapter(db: Session, book: Book, chapter_id: str | None) -> BookChapter | None:
    if not chapter_id:
        return None
    ch = db.get(BookChapter, chapter_id)
    if not ch or ch.book_id != book.id:
        raise HTTPException(status_code=404, detail="Chapter not found in this book.")
    return ch


# ---------------------------------------------------------------------------
# Static routes (must come before /{book_id})
# ---------------------------------------------------------------------------

@router.get("/categories")
def list_categories(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    allowed = adult_allowed(db, user.id)
    stmt = visible_book_filter(select(Book.category, func.count(Book.id)), allowed).group_by(Book.category)
    counts = dict(db.execute(stmt).all())
    out = []
    for c in CATEGORIES:
        out.append({
            "slug": c["slug"], "name": c["name"], "description": c["description"], "emoji": c["emoji"],
            "accent": c["accent"], "adult": c["adult"],
            "book_count": int(counts.get(c["slug"], 0)) if (allowed or not c["adult"]) else 0,
            "hidden": bool(c["adult"] and not allowed),
        })
    sub_counts = {}
    for sc in SELF_HELP_SUBCATEGORIES:
        sub_counts[sc["slug"]] = int(db.scalar(
            visible_book_filter(select(func.count(Book.id)), allowed)
            .where(Book.category == SELF_HELP_SLUG, Book.subcategory == sc["slug"])) or 0)
    subcategories = [{**sc, "book_count": sub_counts[sc["slug"]]} for sc in SELF_HELP_SUBCATEGORIES]
    return {"categories": out, "self_help_subcategories": subcategories, "adult_allowed": allowed}


def _selfhelp_shelves(all_books: list[Book]) -> list[dict]:
    """10 dedicated Self-help shelves built from real catalog books."""
    pool = [b for b in all_books if b.category == SELF_HELP_SLUG and not b.is_adult]

    def text_of(b: Book) -> str:
        return " ".join([b.title or "", b.description or "", " ".join(b.tags or [])]).lower()

    def has_any(b: Book, words: list[str]) -> bool:
        t = text_of(b)
        return any(w in t for w in words)

    def rating_of(b: Book) -> float:
        return float(b.rating_avg if (b.rating_count or 0) > 0 else (b.external_rating or 0))

    def pick(books: list[Book], score, limit: int = 12) -> list[Book]:
        return sorted(books, key=lambda b: (-score(b), b.title))[:limit]

    popularity = lambda b: (b.read_count or 0) * 3 + (b.added_count or 0) * 2 + (b.view_count or 0) * 0.2 + \
        (b.external_rating_count or 0) * 0.01 + rating_of(b) * 2
    defs = [
        ("most_popular", "Most Popular Self-help Books", "Most read and saved by LearnSphere readers",
         pool, popularity),
        ("best_personal_development", "Best Personal Development Books", "Top rated Personal Development and Self Improvement titles",
         [b for b in pool if b.subcategory in ("personal-development", "self-improvement")],
         lambda b: rating_of(b) * 2 + (b.external_rating_count or 0) * 0.01 + popularity(b) * 0.2),
        ("psychology_human_behaviour", "Psychology and Human Behaviour", "How people think, feel and act",
         [b for b in pool if has_any(b, ["psycholog", "behavio", "human nature", "mind", "mental"])],
         lambda b: rating_of(b) * 1.5 + (b.external_rating_count or 0) * 0.01 + popularity(b) * 0.2),
        ("discipline", "Books About Discipline", "Willpower, self-control and steady effort",
         [b for b in pool if has_any(b, ["discipline", "willpower", "will power", "self-control", "concentration",
                                          "perseverance", "determination", "self-denial"])],
         lambda b: rating_of(b) * 1.5 + (b.external_rating_count or 0) * 0.01 + popularity(b) * 0.2),
        ("habits", "Books About Building Better Habits", "Habit loops, routines and small daily changes",
         [b for b in pool if has_any(b, ["habit", "routine", "behavio"])],
         lambda b: rating_of(b) * 1.5 + (b.external_rating_count or 0) * 0.01 + popularity(b) * 0.2),
        ("productivity_focus", "Productivity and Focus", "Time management, attention and deep work",
         [b for b in pool if b.subcategory == "productivity-and-time-management" or
          has_any(b, ["time management", "productivity", "focus", "attention", "efficiency", "industrious"])],
         lambda b: rating_of(b) * 1.5 + (b.external_rating_count or 0) * 0.01 + popularity(b) * 0.2),
        ("emotional_intelligence", "Emotional Intelligence", "Emotions, empathy and self-awareness",
         [b for b in pool if b.subcategory == "emotional-intelligence" or
          has_any(b, ["emotion", "empathy", "anger", "temper", "feelings"])],
         lambda b: rating_of(b) * 1.5 + (b.external_rating_count or 0) * 0.01 + popularity(b) * 0.2),
        ("understanding_yourself", "Books About Understanding Yourself", "Self-knowledge, character and identity",
         [b for b in pool if b.subcategory in ("confidence-and-self-esteem", "personal-development") or
          has_any(b, ["self", "character", "identity", "personality", "consciousness", "self-reliance"])],
         lambda b: rating_of(b) * 1.5 + (b.external_rating_count or 0) * 0.01 + popularity(b) * 0.2),
        ("new_discoveries", "New Discoveries", "Recently added Self-help titles in the catalog",
         pool, lambda b: (b.created_at.timestamp() if b.created_at else 0)),
        ("classic_self_help", "Classic Self-help Books", "Public-domain classics with full text from Project Gutenberg",
         [b for b in pool if b.can_host_full_text],
         lambda b: rating_of(b) * 1.5 + (b.external_rating_count or 0) * 0.01 + (b.publication_year or 0) * -0.001),
    ]
    out = []
    for key, title, subtitle, books, score in defs:
        out.append({"key": key, "title": title, "subtitle": subtitle, "count": len(books),
                    "books": [b for b in pick(books, score)]})
    return out


@router.get("/discover")
def discover(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rp = get_reader_profile(db, user.id)
    allowed = bool(rp.adult_verified_at is not None and not rp.hide_adult)
    all_books = db.scalars(visible_book_filter(select(Book), allowed).order_by(Book.created_at.desc())).all()
    general = [b for b in all_books if not b.is_adult]
    adult = [b for b in all_books if b.is_adult] if allowed else []
    shelf_rows = db.scalars(select(BookshelfItem).where(BookshelfItem.user_id == user.id)).all()
    shelf = {s.book_id: s for s in shelf_rows}
    prog_rows = db.scalars(select(ReadingProgress).where(ReadingProgress.user_id == user.id)).all()
    progress = {p.book_id: p for p in prog_rows}
    coll_rows = db.execute(select(CollectionBook.book_id, CollectionBook.collection_id)
                           .where(CollectionBook.user_id == user.id)).all()
    coll: dict[str, list[str]] = {}
    for bid, cid in coll_rows:
        coll.setdefault(bid, []).append(cid)
    week_ago = utcnow() - timedelta(days=7)
    week_reads = {bid: (cnt or 0) for bid, cnt in db.execute(
        select(Book.id, func.coalesce(func.sum(Book.read_count), 0)).where(Book.id.is_not(None)).group_by(Book.id)
    ).all()} if False else {}
    # Real reading activity in the last 7 days (unique readers) is used as a signal.
    week_rows = db.execute(
        select(ReadingProgress.book_id, func.count(ReadingProgress.id))
        .where(ReadingProgress.last_read_at >= week_ago).group_by(ReadingProgress.book_id)).all()
    week_reads = {bid: int(cnt or 0) for bid, cnt in week_rows}

    def rating_of(b: Book) -> float:
        return float(b.rating_avg if (b.rating_count or 0) > 0 else (b.external_rating or 0))

    def hot(b: Book) -> float:
        return ((b.read_count or 0) * 3 + (b.view_count or 0) * 0.25 + (b.added_count or 0) * 2 +
                week_reads.get(b.id, 0) * 4 + (8 if b.is_bestseller else 0) + (6 if b.is_staff_pick else 0) +
                rating_of(b) * 2)

    def cards(books: list[Book]) -> list[dict]:
        return [book_card(b, shelf, progress, coll) for b in books]

    def shelf_set(pool: list[Book], title: str, key: str, books: list[Book]) -> dict:
        return {"key": key, "title": title, "books": cards(books)}

    trending = sorted(general, key=lambda b: (-hot(b), b.title))[:12]
    popular = sorted(general, key=lambda b: (-(week_reads.get(b.id, 0) * 5 + (b.added_count or 0) * 2 +
                                                (b.read_count or 0) * 2 + rating_of(b) +
                                                (1.5 if b.is_bestseller else 0)), b.title))[:12]
    bestsellers = sorted([b for b in general if b.is_bestseller], key=lambda b: (-hot(b), b.title))[:12] or \
        sorted(general, key=lambda b: (-rating_of(b), b.title))[:12]
    recently_added = sorted(general, key=lambda b: b.created_at or datetime.min, reverse=True)[:12]
    staff = sorted([b for b in general if b.is_staff_pick], key=lambda b: (-rating_of(b), b.title))[:12]
    hidden = sorted([b for b in general if b.is_hidden_gem],
                    key=lambda b: ((b.added_count or 0), -rating_of(b), b.title))[:12]

    # Recommendations (deterministic, based on real interests and shelf)
    profile = db.get(Profile, user.id)
    interests = [str(i).lower() for i in (profile.interests or [])] if profile else []
    fav_cats: dict[str, float] = {}
    for bid, st in shelf.items():
        b = next((x for x in all_books if x.id == bid), None)
        if not b:
            continue
        w = 2.0 if st.is_favourite else (1.2 if st.status == "finished" else 0.5)
        fav_cats[b.category] = fav_cats.get(b.category, 0) + w
    excluded = {s.book_id for s in shelf_rows if s.status in ("finished", "abandoned")} | \
               {bid for bid, p in progress.items() if (p.progress_percent or 0) > 0}

    def rec_score(b: Book) -> float:
        s = fav_cats.get(b.category, 0) * 2
        for i in interests:
            if i and (i in category_name(b.category).lower() or any(i in t.lower() or t.lower() in i for t in (b.tags or []))):
                s += 2.5
        s += rating_of(b) * 0.6 + (0.4 if b.is_staff_pick else 0) + (0.2 if b.is_bestseller else 0)
        return s

    rec_pool = [b for b in general if b.id not in excluded] or general
    recs = sorted(rec_pool, key=lambda b: (-rec_score(b), b.title))[:12]
    rec_basis = ("Based on your interests and bookshelf" if (interests or fav_cats) else
                 "Popular with new readers while we learn your taste")
    adult_recs = sorted([b for b in adult if b.id not in excluded] or adult,
                        key=lambda b: (-(fav_cats.get(b.category, 0) * 2 + rating_of(b) * 0.6), b.title))[:12]

    # Continue reading
    cont_prog = sorted([p for p in prog_rows if 0 < (p.progress_percent or 0) < 100 or
                        (p.seconds_read or 0) > 0 and (p.progress_percent or 0) < 100],
                       key=lambda p: p.last_read_at or datetime.min, reverse=True)[:12]
    book_by_id = {b.id: b for b in all_books}
    cont_books = [book_by_id[p.book_id] for p in cont_prog if p.book_id in book_by_id]

    # Similar to favourites (or to the most recent finished/reading books)
    similar = []
    similar_basis = []
    fav_books = [book_by_id[bid] for bid, st in shelf.items() if st.is_favourite and bid in book_by_id]
    if not fav_books:
        fav_books = [book_by_id[bid] for bid, st in shelf.items() if st.status == "finished" and bid in book_by_id]
    if fav_books:
        seed_cats = {b.category for b in fav_books[:5]}
        seed_authors = {b.author for b in fav_books[:5]}
        similar_basis = sorted({category_name(c) for c in seed_cats})
        seen_fav = {b.id for b in fav_books}
        pool = [b for b in general if b.id not in seen_fav and not any(p.book_id == b.id for p in prog_rows)]
        similar = sorted(pool, key=lambda b: (-((3 if b.category in seed_cats else 0) +
                                                  (3 if b.author in seed_authors else 0) + rating_of(b)), b.title))[:12]

    general_shelves = [
        shelf_set(general, "Trending books", "trending", trending),
        shelf_set(general, "Popular this week", "popular_weekly", popular),
        shelf_set(general, "Bestsellers", "bestsellers", bestsellers),
        shelf_set(general, "Recently added", "recently_added", recently_added),
        shelf_set(general, "Staff picks", "staff_picks", staff),
        shelf_set(general, "Hidden gems", "hidden_gems", hidden),
    ]
    adult_shelves = []
    if allowed and adult:
        adult_shelves = [
            shelf_set(adult, "Trending in 18+", "adult_trending", sorted(adult, key=lambda b: (-hot(b), b.title))[:12]),
            shelf_set(adult, "Popular in 18+", "adult_popular",
                      sorted(adult, key=lambda b: (-(week_reads.get(b.id, 0) * 5 + rating_of(b)), b.title))[:12]),
            shelf_set(adult, "Staff picks in 18+", "adult_staff_picks",
                      [b for b in adult if b.is_staff_pick][:12] or adult[:8]),
        ]
    # Category cards for the category strip
    counts = dict(db.execute(visible_book_filter(select(Book.category, func.count(Book.id)), allowed)
                             .group_by(Book.category)).all())
    categories = [{**c, "book_count": int(counts.get(c["slug"], 0))} for c in CATEGORIES]
    shelf_map, prog_map, coll_map = user_state(db, user.id, [b.id for b in all_books])
    self_help_shelves = [
        {"key": s["key"], "title": s["title"], "subtitle": s["subtitle"], "count": s["count"],
         "books": cards(s["books"])}
        for s in _selfhelp_shelves(all_books)
    ]
    sh_books = [b for b in all_books if b.category == SELF_HELP_SLUG and not b.is_adult]
    self_help_summary = {
        "total": len(sh_books),
        "full_text": sum(1 for b in sh_books if b.can_host_full_text),
        "metadata_only": sum(1 for b in sh_books if not b.can_host_full_text),
        "subcategories": len(SELF_HELP_SUBCATEGORIES),
    }

    return {
        "shelves": general_shelves,
        "self_help_shelves": self_help_shelves,
        "self_help_summary": self_help_summary,
        "self_help_subcategories": [
            {**sc, "book_count": sum(1 for b in sh_books if b.subcategory == sc["slug"])}
            for sc in SELF_HELP_SUBCATEGORIES
        ],
        "adult_shelves": adult_shelves,
        "recommended": cards(recs),
        "recommended_basis": rec_basis,
        "adult_recommended": cards(adult_recs) if allowed else [],
        "continue_reading": [book_card(book_by_id[p.book_id], shelf, progress, coll) for p in cont_prog
                             if p.book_id in book_by_id],
        "similar": cards(similar),
        "similar_basis": similar_basis,
        "categories": categories,
        "reader": reader_profile_out(rp),
        "generated_at": utcnow().isoformat() + "Z",
    }


@router.get("/search/facets")
def search_facets(q: str | None = None, category: str | None = None, user: User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    allowed = adult_allowed(db, user.id)
    stmt = visible_book_filter(select(Book), allowed)
    if q and q.strip():
        like = f"%{q.strip()[:100]}%"
        stmt = stmt.where(or_(Book.title.ilike(like), Book.author.ilike(like), Book.description.ilike(like),
                              Book.category.ilike(like)))
    if category and category != "all":
        stmt = stmt.where(Book.category == category)
    rows = db.scalars(stmt.limit(1000)).all()
    author_counts: dict[str, int] = {}
    years = []
    for b in rows:
        if b.author:
            author_counts[b.author] = author_counts.get(b.author, 0) + 1
        if b.publication_year:
            years.append(b.publication_year)
    authors = [a for a, _ in sorted(author_counts.items(), key=lambda x: (-x[1], x[0]))[:60]]
    return {"authors": authors, "year_min": min(years) if years else None, "year_max": max(years) if years else None}


@router.get("")
def list_books(q: str | None = None, category: str | None = None, subcategory: str | None = None,
               author: str | None = None, year_min: int | None = None, year_max: int | None = None,
               min_rating: float | None = Query(default=None, ge=0, le=5),
               sort: str = "relevance", page: int = Query(default=1, ge=1), limit: int = Query(default=24, ge=1, le=60),
               user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if sort not in SORTS:
        raise HTTPException(status_code=422, detail="Unknown sort order.")
    allowed = adult_allowed(db, user.id)
    stmt = visible_book_filter(select(Book), allowed)
    base_stmt = stmt
    if q and q.strip():
        like = f"%{q.strip()[:100]}%"
        base_stmt = base_stmt.where(or_(Book.title.ilike(like), Book.author.ilike(like), Book.description.ilike(like),
                                        Book.category.ilike(like)))
    if category and category not in ("all", ""):
        if category not in BY_SLUG:
            raise HTTPException(status_code=422, detail="Unknown book category.")
        base_stmt = base_stmt.where(Book.category == category)
    if subcategory and subcategory not in ("all", ""):
        if subcategory not in SUB_BY_SLUG:
            raise HTTPException(status_code=422, detail="Unknown Self-help subcategory.")
        base_stmt = base_stmt.where(Book.subcategory == subcategory)
    scope = db.scalars(base_stmt.order_by(Book.created_at.desc()).limit(1200)).all()
    # Facets before author/year/rating filters
    author_counts: dict[str, int] = {}
    years = []
    for b in scope:
        if b.author:
            author_counts[b.author] = author_counts.get(b.author, 0) + 1
        if b.publication_year:
            years.append(b.publication_year)
    facets = {
        "authors": [a for a, _ in sorted(author_counts.items(), key=lambda x: (-x[1], x[0]))[:60]],
        "year_min": min(years) if years else None, "year_max": max(years) if years else None,
    }
    rows = scope
    if author:
        rows = [b for b in rows if b.author == author]
    if year_min is not None:
        rows = [b for b in rows if (b.publication_year or 0) >= year_min]
    if year_max is not None:
        rows = [b for b in rows if b.publication_year and b.publication_year <= year_max]
    if min_rating is not None:
        rows = [b for b in rows if ((b.rating_avg if (b.rating_count or 0) > 0 else (b.external_rating or 0)) >= min_rating)]

    def rating_of(b: Book) -> float:
        return float(b.rating_avg if (b.rating_count or 0) > 0 else (b.external_rating or 0))

    qt = (q or "").strip().lower()
    if sort == "popular":
        rows.sort(key=lambda b: (-((b.read_count or 0) * 3 + (b.added_count or 0) * 2 + (b.view_count or 0) * 0.2 +
                                    (5 if b.is_bestseller else 0)), b.title))
    elif sort == "rating":
        rows.sort(key=lambda b: (-rating_of(b), -(b.rating_count or b.external_rating_count or 0), b.title))
    elif sort == "newest":
        rows.sort(key=lambda b: b.created_at or datetime.min, reverse=True)
    elif sort == "title":
        rows.sort(key=lambda b: b.title.lower())
    elif sort == "year":
        rows.sort(key=lambda b: (-(b.publication_year or 0), b.title))
    else:
        if qt:
            rows.sort(key=lambda b: (0 if b.title.lower().startswith(qt) else 1 if qt in b.title.lower() else 2,
                                     -((b.read_count or 0) + (1 if b.is_bestseller else 0)), b.title))
        else:
            rows.sort(key=lambda b: (-(float(b.external_rating or b.rating_avg or 0) + (1 if b.is_staff_pick else 0)), b.title))
    total = len(rows)
    start = (page - 1) * limit
    page_rows = rows[start:start + limit]
    shelf, progress, coll = user_state(db, user.id, [b.id for b in page_rows])
    books = [book_card(b, shelf, progress, coll) for b in page_rows]
    for b in books:
        if b["is_adult"]:
            b["description"] = ""
    return {"books": books, "total": total, "page": page, "limit": limit, "pages": (total + limit - 1) // limit,
            "facets": facets, "adult_allowed": allowed, "sort": sort}


PROVIDER_IDS = {"all", "openlibrary", "gutenberg", "googlebooks", "internetarchive"}


def _mark_catalog_hits(db: Session, results: list[dict], allowed: bool) -> list[dict]:
    keys = [r["work_key"] for r in results if r.get("work_key")]
    by_key = {b.open_library_key: b for b in db.scalars(select(Book).where(Book.open_library_key.in_(keys))).all()} if keys else {}
    by_ta: dict[str, Book] = {}
    for b in db.scalars(select(Book)).all():
        by_ta.setdefault(dedupe_key(b.title, b.author), b)
    out = []
    for r in results:
        b = by_key.get(r.get("work_key")) or by_ta.get(dedupe_key(r["title"], r["author"]))
        if b:
            if b.is_adult and not allowed:
                continue
            r["already_in_catalog"] = True
            r["book_id"] = b.id
            r["availability"] = {"type": "full_text", "label": "Full text available · read in app", "short": "Read in app"} \
                if b.can_host_full_text else {
                    "type": "borrow", "label": "Borrow via Open Library", "short": "Borrow"} if r["availability"]["type"] == "borrow" else {
                    "type": "metadata_only", "label": "In catalog · metadata only", "short": "Metadata only"}
        out.append(r)
    return out


@router.get("/discover/live")
def discover_live(q: str = "", page: int = Query(default=1, ge=1, le=20), limit: int = Query(default=20, ge=1, le=40),
                  provider: str = "all", user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Live, cached, de-duplicated search across Open Library, Project Gutenberg,
    Google Books and Internet Archive. Every result has an honest availability label."""
    q = (q or "").strip()
    if len(q) < 2:
        raise HTTPException(status_code=422, detail="Type at least two characters to search.")
    if provider not in PROVIDER_IDS:
        raise HTTPException(status_code=422, detail="Unknown provider.")
    payload = live_search(q, page=page, limit=limit, provider=provider)
    payload["results"] = _mark_catalog_hits(db, payload["results"], adult_allowed(db, user.id))
    payload["available_types"] = [
        {"type": "full_text", "label": "Full text available · read in app"},
        {"type": "public_domain_epub", "label": "Public-domain EPUB/PDF available"},
        {"type": "borrow", "label": "Borrow via an authorised provider"},
        {"type": "metadata_only", "label": "Metadata only · external link"},
    ]
    return payload


@router.get("/external/search")
def external_search(q: str = "", page: int = Query(default=1, ge=1, le=20),
                    limit: int = Query(default=20, ge=1, le=40), provider: str = "all",
                    user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Live multi-provider book search (same as /discover/live, kept for older clients)."""
    if len((q or "").strip()) < 2:
        raise HTTPException(status_code=422, detail="Type at least two characters to search.")
    if provider not in PROVIDER_IDS:
        raise HTTPException(status_code=422, detail="Unknown provider.")
    payload = live_search(q, page=page, limit=limit, provider=provider)
    payload["results"] = _mark_catalog_hits(db, payload["results"], adult_allowed(db, user.id))
    payload["source"] = "Open Library"  # legacy field for older clients
    payload["sources"] = ["Open Library", "Project Gutenberg", "Google Books", "Internet Archive"]
    return payload


@router.get("/self-help/shelves")
def self_help_shelves(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    allowed = adult_allowed(db, user.id)
    rows = db.scalars(visible_book_filter(select(Book).where(Book.category == SELF_HELP_SLUG), allowed)
                      .order_by(Book.created_at.desc())).all()
    cards = books_out(db, user.id, rows)
    by_id = {c["id"]: c for c in cards}
    shelves = []
    for s in _selfhelp_shelves(rows):
        shelves.append({"key": s["key"], "title": s["title"], "subtitle": s["subtitle"], "count": s["count"],
                        "books": [by_id[b.id] for b in s["books"] if b.id in by_id]})
    full = sum(1 for b in rows if b.can_host_full_text)
    subs = [{"slug": sc["slug"], "name": sc["name"], "emoji": sc["emoji"], "description": sc["description"],
             "book_count": sum(1 for b in rows if b.subcategory == sc["slug"])} for sc in SELF_HELP_SUBCATEGORIES]
    return {"shelves": shelves, "subcategories": subs,
            "summary": {"total": len(rows), "full_text": full, "metadata_only": len(rows) - full}}


@router.post("/from-gutenberg/{gutenberg_id}", status_code=201)
def add_from_gutenberg(gutenberg_id: int, category: str = SELF_HELP_SLUG, subcategory: str | None = None,
                        user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Add a real Project Gutenberg book (verified public-domain EPUB) to the catalog."""
    cat = _cat_or_400(category)
    if cat["adult"] and not adult_allowed(db, user.id):
        raise HTTPException(status_code=403, detail="Verify that you are 18+ and turn on adult content first.")
    if subcategory and subcategory not in SUB_BY_SLUG:
        raise HTTPException(status_code=422, detail="Unknown Self-help subcategory.")
    try:
        book = import_gutenberg_book(db, gutenberg_id, category, subcategory)
    except (BookContentUnavailable, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return book_out(book, detail=True)


@router.post("/from-openlibrary", status_code=201)
def add_from_openlibrary(body: OpenLibraryImportBody, user: User = Depends(get_current_user),
                         db: Session = Depends(get_db)):
    cat = _cat_or_400(body.category)
    if cat["adult"] and not adult_allowed(db, user.id):
        raise HTTPException(status_code=403, detail="Verify that you are 18+ and turn on adult content first.")
    try:
        book = import_openlibrary_book(db, body.work_key, body.category)
    except (BookContentUnavailable, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return book_out(book, detail=True)


# ---- Reader profile, age gate and monthly goal ----

@router.get("/reader/profile")
def get_reader(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rp = get_reader_profile(db, user.id)
    return {"reader": reader_profile_out(rp), "stats": reading_stats(db, user.id)}


@router.put("/reader/profile")
def update_reader(body: ReaderProfileBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rp = get_reader_profile(db, user.id)
    if body.monthly_goal_minutes is not None:
        rp.monthly_goal_minutes = body.monthly_goal_minutes
    if body.monthly_goal_books is not None:
        rp.monthly_goal_books = body.monthly_goal_books
    if body.hide_adult is not None:
        if not body.hide_adult and rp.adult_verified_at is None:
            raise HTTPException(status_code=403, detail="Confirm that you are 18 or older before turning on adult content.")
        rp.hide_adult = bool(body.hide_adult)
    rp.updated_at = utcnow()
    db.commit()
    return {"reader": reader_profile_out(rp), "stats": reading_stats(db, user.id)}


@router.post("/reader/verify-age")
def verify_age(body: AgeVerifyBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not body.confirm:
        raise HTTPException(status_code=422, detail="You must confirm that you are 18 or older.")
    rp = get_reader_profile(db, user.id)
    if rp.adult_verified_at is None:
        rp.adult_verified_at = utcnow()
    rp.hide_adult = False
    rp.updated_at = utcnow()
    db.commit()
    return {"reader": reader_profile_out(rp), "message": "Age confirmed. Adult categories are now visible. You can hide them at any time."}


@router.post("/reader/hide-adult")
def hide_adult(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rp = get_reader_profile(db, user.id)
    rp.hide_adult = True
    rp.updated_at = utcnow()
    db.commit()
    return {"reader": reader_profile_out(rp), "message": "Adult content is hidden."}


# ---- Bookshelf, collections and stats ----

@router.get("/shelf")
def my_shelf(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rp = get_reader_profile(db, user.id)
    items = db.scalars(select(BookshelfItem).where(BookshelfItem.user_id == user.id)
                       .order_by(BookshelfItem.updated_at.desc())).all()
    ids = [s.book_id for s in items]
    books = {b.id: b for b in db.scalars(select(Book).where(Book.id.in_(ids))).all()} if ids else {}
    allowed = bool(rp.adult_verified_at is not None and not rp.hide_adult)
    shelf_map = {s.book_id: s for s in items}
    prog_map = {p.book_id: p for p in db.scalars(select(ReadingProgress).where(
        ReadingProgress.user_id == user.id)).all()}
    coll_rows = db.execute(select(CollectionBook.book_id, CollectionBook.collection_id)
                           .where(CollectionBook.user_id == user.id)).all()
    coll_map: dict[str, list[str]] = {}
    hidden_adult = 0
    for bid, cid in coll_rows:
        coll_map.setdefault(bid, []).append(cid)

    def group(pred) -> list[dict]:
        nonlocal hidden_adult
        out = []
        for s in items:
            b = books.get(s.book_id)
            if not b or not pred(s):
                continue
            if b.is_adult and not allowed:
                hidden_adult += 1
                continue
            out.append(book_card(b, shelf_map, prog_map, coll_map))
        return out

    reading = sorted(group(lambda s: s.status == "reading"),
                     key=lambda c: prog_map.get(c["id"]).last_read_at if prog_map.get(c["id"]) else datetime.min,
                     reverse=True)
    collections = db.scalars(select(ReadingCollection).where(ReadingCollection.user_id == user.id)
                             .order_by(ReadingCollection.created_at.desc())).all()
    return {
        "currently_reading": reading,
        "want_to_read": group(lambda s: s.status == "want_to_read"),
        "finished": group(lambda s: s.status == "finished"),
        "favourites": group(lambda s: s.is_favourite),
        "abandoned": group(lambda s: s.status == "abandoned"),
        "collections": [collection_out(db, c, user.id) for c in collections],
        "stats": reading_stats(db, user.id),
        "reader": reader_profile_out(rp),
        "hidden_adult_count": hidden_adult,
    }


@router.get("/collections")
def list_collections(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(ReadingCollection).where(ReadingCollection.user_id == user.id)
                      .order_by(ReadingCollection.created_at.desc())).all()
    return {"collections": [collection_out(db, c, user.id) for c in rows]}


@router.post("/collections", status_code=201)
def create_collection(body: CollectionBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    name = body.name.strip()
    if db.scalar(select(ReadingCollection).where(ReadingCollection.user_id == user.id,
                                                 func.lower(ReadingCollection.name) == name.lower())):
        raise HTTPException(status_code=409, detail="You already have a collection with that name.")
    coll = ReadingCollection(user_id=user.id, name=name[:100], description=body.description.strip()[:500])
    db.add(coll)
    db.commit()
    db.refresh(coll)
    return collection_out(db, coll, user.id, with_books=True)


def _owned_collection(db, coll_id: str, user: User) -> ReadingCollection:
    coll = db.get(ReadingCollection, coll_id)
    if not coll or coll.user_id != user.id:
        raise HTTPException(status_code=404, detail="Collection not found.")
    return coll


@router.get("/collections/{coll_id}")
def get_collection(coll_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return collection_out(db, _owned_collection(db, coll_id, user), user.id, with_books=True)


@router.patch("/collections/{coll_id}")
def update_collection(coll_id: str, body: CollectionBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    coll = _owned_collection(db, coll_id, user)
    coll.name = body.name.strip()[:100]
    coll.description = body.description.strip()[:500]
    coll.updated_at = utcnow()
    db.commit()
    return collection_out(db, coll, user.id, with_books=True)


@router.delete("/collections/{coll_id}")
def delete_collection(coll_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    coll = _owned_collection(db, coll_id, user)
    db.delete(coll)
    db.commit()
    return {"ok": True}


@router.post("/collections/{coll_id}/books", status_code=201)
def add_to_collection(coll_id: str, body: CollectionBookBody, user: User = Depends(get_current_user),
                      db: Session = Depends(get_db)):
    coll = _owned_collection(db, coll_id, user)
    try:
        book = resolve_book(db, body.book_id, user.id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    existing = db.scalar(select(CollectionBook).where(CollectionBook.collection_id == coll.id,
                                                      CollectionBook.book_id == book.id))
    if not existing:
        db.add(CollectionBook(collection_id=coll.id, user_id=user.id, book_id=book.id))
        db.commit()
    return collection_out(db, coll, user.id, with_books=True)


@router.delete("/collections/{coll_id}/books/{book_id}")
def remove_from_collection(coll_id: str, book_id: str, user: User = Depends(get_current_user),
                           db: Session = Depends(get_db)):
    coll = _owned_collection(db, coll_id, user)
    row = db.scalar(select(CollectionBook).where(CollectionBook.collection_id == coll.id,
                                                 CollectionBook.book_id == book_id))
    if row:
        db.delete(row)
        db.commit()
    return collection_out(db, coll, user.id, with_books=True)


@router.post("/recommend")
async def recommend(body: BookRecommendBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return await book_ai.recommend_books(db, user, preference=body.preference, include_adult=body.include_adult)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Per-book routes
# ---------------------------------------------------------------------------

@router.get("/{book_id}")
def book_detail(book_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        book = resolve_book(db, book_id, user.id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    book.view_count = (book.view_count or 0) + 1
    db.commit()
    data = book_out(book, detail=True)
    shelf = get_shelf_item(db, user.id, book.id)
    prog = db.scalar(select(ReadingProgress).where(ReadingProgress.user_id == user.id,
                                                   ReadingProgress.book_id == book.id))
    if shelf:
        data["shelf_status"] = shelf.status
        data["is_favourite"] = bool(shelf.is_favourite)
    if prog:
        data["progress_percent"] = round(float(prog.progress_percent or 0), 1)
        data["current_chapter_id"] = prog.current_chapter_id
        data["current_page"] = prog.current_page
        data["last_read_at"] = prog.last_read_at.isoformat() + "Z" if prog.last_read_at else None
    data["collections"] = [collection_out(db, c, user.id) for c in db.scalars(
        select(ReadingCollection).where(ReadingCollection.user_id == user.id)
        .order_by(ReadingCollection.created_at.desc())).all()] if shelf else []
    data["collection_ids"] = [c.id for c in (db.scalars(select(ReadingCollection).where(
        ReadingCollection.id.in_([r[0] for r in db.execute(select(CollectionBook.collection_id)
                                                           .where(CollectionBook.book_id == book.id,
                                                                  CollectionBook.user_id == user.id)).all()] or [""]))).all())]
    # Reviews summary + user's review
    dist_rows = db.execute(select(BookReview.rating, func.count(BookReview.id))
                           .where(BookReview.book_id == book.id).group_by(BookReview.rating)).all()
    distribution = {str(i): 0 for i in range(1, 6)}
    for r, c in dist_rows:
        distribution[str(int(r))] = int(c)
    data["review_summary"] = {"average": round(float(book.rating_avg or 0), 2) if book.rating_count else None,
                              "count": book.rating_count or 0, "distribution": distribution}
    mine = db.scalar(select(BookReview).where(BookReview.book_id == book.id, BookReview.user_id == user.id))
    data["my_review"] = _review_out(mine, user) if mine else None
    reviews = db.scalars(select(BookReview).where(BookReview.book_id == book.id)
                         .order_by(BookReview.created_at.desc()).limit(12)).all()
    names = {u.id: u.name for u in db.scalars(select(User).where(User.id.in_([r.user_id for r in reviews]))).all()} if reviews else {}
    data["reviews"] = [_review_out(r, user, names.get(r.user_id, "Reader")) for r in reviews]
    # Preview: original text when loaded, otherwise catalog description (clearly labelled)
    if book.content_status == "ready":
        first = db.scalar(select(BookChapter).where(BookChapter.book_id == book.id).order_by(BookChapter.position))
        if first and (first.text or "").strip():
            data["preview"] = {"kind": "original_text", "label": f"Original text preview · {first.title}",
                               "text": (first.text or "")[:1600]}
        else:
            data["preview"] = _catalog_preview(book)
    else:
        data["preview"] = _catalog_preview(book)
    data["similar"] = book_ai.similar_books(db, book, user.id, adult_allowed(db, user.id), limit=8)
    return data


def _catalog_preview(book: Book) -> dict:
    if book.can_host_full_text:
        return {"kind": "catalog", "label": "Catalog description · full text loads in the reader",
                "text": book.description or "No description is available for this book."}
    return {"kind": "catalog", "label": "Catalog description · full text is not hosted",
            "text": (book.description or "No description is available for this book.") +
                    ("" if (book.borrow_url or book.purchase_url) else "")}


def _review_out(r: BookReview, user: User, name: str | None = None) -> dict:
    return {
        "id": r.id, "user_id": r.user_id, "user_name": name or user.name, "rating": r.rating,
        "title": r.title or "", "body": r.body or "", "contains_spoilers": bool(r.contains_spoilers),
        "created_at": r.created_at.isoformat() + "Z" if r.created_at else None,
        "updated_at": r.updated_at.isoformat() + "Z" if r.updated_at else None,
        "is_mine": r.user_id == user.id,
    }


# ---- Reading content ----

@router.get("/{book_id}/content")
def book_content(book_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        book = resolve_book(db, book_id, user.id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if not book.can_host_full_text:
        raise HTTPException(status_code=409,
                            detail="LearnSphere does not host the full text of this book. Use the Open Library or bookstore links to borrow or buy a legal copy.")
    try:
        ensure_content(db, book)
    except BookContentUnavailable as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    db.refresh(book)
    chapters = db.scalars(select(BookChapter).where(BookChapter.book_id == book.id)
                          .order_by(BookChapter.position)).all()
    if book.format == "pdf":
        chapter_list = [{"id": c.id, "position": c.position, "kind": "page", "title": c.title,
                         "page_number": c.page_number, "char_count": c.char_count, "text": c.text or ""} for c in chapters]
    else:
        chapter_list = [{"id": c.id, "position": c.position, "kind": c.kind, "title": c.title, "html": c.html or "",
                         "char_count": c.char_count, "page_number": c.page_number} for c in chapters]
    prog = db.scalar(select(ReadingProgress).where(ReadingProgress.user_id == user.id,
                                                   ReadingProgress.book_id == book.id))
    shelf = get_shelf_item(db, user.id, book.id)
    if not shelf and prog and (prog.seconds_read or 0) >= 0:
        # Opening the reader puts a book on the Currently reading shelf.
        upsert_shelf(db, user.id, book, status="reading")
        shelf = get_shelf_item(db, user.id, book.id)
    if not prog:
        prog = ReadingProgress(user_id=user.id, book_id=book.id)
        db.add(prog)
        book.read_count = (book.read_count or 0) + 1
    prog.last_read_at = utcnow()
    db.commit()
    return {
        "book": book_out(book, shelf=shelf, progress=prog),
        "format": book.format, "title": book.title, "author": book.author,
        "chapters": chapter_list, "toc": book.toc or [],
        "reader": {
            "progress": _progress_out(prog),
            "bookmarks": _bookmarks_out(db, user.id, book.id),
            "highlights": _highlights_out(db, user.id, book.id),
            "notes": _notes_out(db, user.id, book.id),
        },
    }


@router.get("/{book_id}/file")
def book_file(book_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        book = resolve_book(db, book_id, user.id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if not book.can_host_full_text:
        raise HTTPException(status_code=409, detail="This book's file is not hosted by LearnSphere.")
    if (book.format or "").lower() not in ("pdf", "epub"):
        raise HTTPException(status_code=409, detail="A downloadable file is not available for this book.")
    try:
        ensure_content(db, book)
        data = book_file_bytes(book)
    except BookContentUnavailable as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    media = "application/pdf" if book.format == "pdf" else "application/epub+zip"
    return Response(content=data, media_type=media, headers={
        "Content-Disposition": f'inline; filename="book-{book.id}.{book.format}"',
        "Cache-Control": "private, max-age=3600",
    })


@router.get("/{book_id}/search")
def search_in_book(book_id: str, q: str = "", chapter_id: str | None = None,
                   user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        book = resolve_book(db, book_id, user.id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if not book.can_host_full_text:
        raise HTTPException(status_code=409, detail="Search inside this book is not available because its full text is not hosted.")
    try:
        ensure_content(db, book)
    except BookContentUnavailable as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    results = book_search(db, book, q)
    if chapter_id:
        results = [r for r in results if r["chapter_id"] == chapter_id]
    return {"results": results, "total": len(results), "query": q.strip()}


def _progress_out(p: ReadingProgress) -> dict:
    return {
        "book_id": p.book_id, "current_chapter_id": p.current_chapter_id,
        "current_chapter_position": p.current_chapter_position or 0, "current_page": p.current_page or 1,
        "scroll_percent": round(float(p.scroll_percent or 0), 2),
        "progress_percent": round(float(p.progress_percent or 0), 1),
        "seconds_read": p.seconds_read or 0, "pages_read": round(float(p.pages_read or 0), 1),
        "started_at": p.started_at.isoformat() + "Z" if p.started_at else None,
        "last_read_at": p.last_read_at.isoformat() + "Z" if p.last_read_at else None,
        "finished_at": p.finished_at.isoformat() + "Z" if p.finished_at else None,
    }


@router.post("/{book_id}/progress")
def update_progress(book_id: str, body: BookProgressBody, user: User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    try:
        book = resolve_book(db, book_id, user.id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if body.chapter_id:
        _validate_chapter(db, book, body.chapter_id)
    prog = db.scalar(select(ReadingProgress).where(ReadingProgress.user_id == user.id,
                                                   ReadingProgress.book_id == book.id))
    is_new = prog is None
    if is_new:
        prog = ReadingProgress(user_id=user.id, book_id=book.id, started_at=utcnow())
        db.add(prog)
        book.read_count = (book.read_count or 0) + 1
    total_chapters = max(1, int(book.chapter_count or 1))
    if body.chapter_id is not None:
        prog.current_chapter_id = body.chapter_id
    if body.chapter_position is not None:
        prog.current_chapter_position = body.chapter_position
    if body.page is not None:
        prog.current_page = body.page
    if body.scroll_percent is not None:
        prog.scroll_percent = max(0.0, min(100.0, body.scroll_percent))
    if body.progress_percent is not None:
        prog.progress_percent = max(0.0, min(100.0, body.progress_percent))
    elif book.format == "pdf" and body.page is not None:
        pages = max(1, int(book.page_count or total_chapters))
        prog.progress_percent = max(0.0, min(100.0, round(100.0 * body.page / pages, 2)))
    else:
        pos = prog.current_chapter_position or 0
        scroll = float(prog.scroll_percent or 0)
        prog.progress_percent = max(0.0, min(100.0, round(100.0 * (pos + scroll / 100.0) / total_chapters, 2)))
    added_seconds = int(body.seconds_delta or 0)
    added_pages = float(body.pages_delta or 0.0)
    if added_pages <= 0 and added_seconds > 0 and (book.page_count or 0) > 0:
        # Estimate pages from elapsed time only when the client did not measure pages directly.
        added_pages = 0.0
    prog.seconds_read = int(prog.seconds_read or 0) + added_seconds
    prog.pages_read = round(float(prog.pages_read or 0) + added_pages, 2)
    prog.last_read_at = utcnow()
    shelf = get_shelf_item(db, user.id, book.id)
    if not shelf:
        upsert_shelf(db, user.id, book, status="reading")
    elif shelf.status == "want_to_read" and (prog.progress_percent or 0) > 0:
        shelf.status = "reading"
        shelf.updated_at = utcnow()
    if (prog.progress_percent or 0) >= 100 and shelf and shelf.status == "reading":
        shelf.status = "finished"
        shelf.updated_at = utcnow()
        prog.finished_at = prog.finished_at or utcnow()
    record_reading_activity(db, user.id, book.id, added_seconds, added_pages)
    db.commit()
    db.refresh(prog)
    shelf = get_shelf_item(db, user.id, book.id)
    return {"progress": _progress_out(prog),
            "shelf_status": shelf.status if shelf else None,
            "is_favourite": bool(shelf.is_favourite) if shelf else False,
            "stats": reading_stats(db, user.id)}


# ---- Shelf actions ----

@router.put("/{book_id}/shelf")
def set_shelf(book_id: str, body: BookShelfBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        book = resolve_book(db, book_id, user.id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if body.status is None and body.is_favourite is None:
        raise HTTPException(status_code=422, detail="Send a shelf status or a favourite flag.")
    if body.status is not None and body.status not in SHELF_STATUSES:
        raise HTTPException(status_code=422, detail="Shelf status must be want_to_read, reading, finished or abandoned.")
    try:
        item = upsert_shelf(db, user.id, book, status=body.status, is_favourite=body.is_favourite)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    db.commit()
    prog = db.scalar(select(ReadingProgress).where(ReadingProgress.user_id == user.id, ReadingProgress.book_id == book.id))
    data = book_out(book, shelf=item, progress=prog)
    return {"book": data, "shelf_status": item.status, "is_favourite": bool(item.is_favourite)}


@router.delete("/{book_id}/shelf")
def remove_shelf(book_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        book = resolve_book(db, book_id, user.id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    item = get_shelf_item(db, user.id, book.id)
    if item:
        db.delete(item)
        book.added_count = max(0, (book.added_count or 0) - 1)
        db.commit()
    return {"ok": True, "shelf_status": None, "is_favourite": False}


# ---- Reviews ----

@router.get("/{book_id}/reviews")
def list_reviews(book_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        book = resolve_book(db, book_id, user.id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    rows = db.scalars(select(BookReview).where(BookReview.book_id == book.id)
                      .order_by(BookReview.created_at.desc()).limit(50)).all()
    names = {u.id: u.name for u in db.scalars(select(User).where(User.id.in_([r.user_id for r in rows]))).all()} if rows else {}
    dist = {str(i): 0 for i in range(1, 6)}
    for r, c in db.execute(select(BookReview.rating, func.count(BookReview.id)).where(BookReview.book_id == book.id)
                           .group_by(BookReview.rating)).all():
        dist[str(int(r))] = int(c)
    return {
        "reviews": [_review_out(r, user, names.get(r.user_id, "Reader")) for r in rows],
        "summary": {"average": round(float(book.rating_avg or 0), 2) if book.rating_count else None,
                    "count": book.rating_count or 0, "distribution": dist},
        "my_review": _review_out(next((r for r in rows if r.user_id == user.id), None), user) if any(r.user_id == user.id for r in rows) else None,
    }


@router.put("/{book_id}/review")
def upsert_review(book_id: str, body: BookReviewBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        book = resolve_book(db, book_id, user.id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    review = db.scalar(select(BookReview).where(BookReview.book_id == book.id, BookReview.user_id == user.id))
    if not review:
        review = BookReview(book_id=book.id, user_id=user.id)
        db.add(review)
    review.rating = body.rating
    review.title = body.title.strip()[:200]
    review.body = body.body.strip()[:8000]
    review.contains_spoilers = bool(body.contains_spoilers)
    review.updated_at = utcnow()
    db.flush()
    refresh_rating(db, book)
    db.commit()
    db.refresh(review)
    return {"review": _review_out(review, user), "summary": {"average": round(float(book.rating_avg or 0), 2),
                                                             "count": book.rating_count or 0}}


@router.delete("/{book_id}/review")
def delete_review(book_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        book = resolve_book(db, book_id, user.id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    review = db.scalar(select(BookReview).where(BookReview.book_id == book.id, BookReview.user_id == user.id))
    if review:
        db.delete(review)
        db.flush()
        refresh_rating(db, book)
        db.commit()
    return {"ok": True, "average": round(float(book.rating_avg or 0), 2), "count": book.rating_count or 0}


# ---- Bookmarks, highlights and notes ----

def _bookmark_out(b: BookBookmark) -> dict:
    return {"id": b.id, "book_id": b.book_id, "chapter_id": b.chapter_id, "chapter_position": b.chapter_position,
            "page_number": b.page_number, "position": b.position or "", "label": b.label or "", "note": b.note or "",
            "created_at": b.created_at.isoformat() + "Z" if b.created_at else None}


def _bookmarks_out(db: Session, user_id: str, book_id: str) -> list[dict]:
    rows = db.scalars(select(BookBookmark).where(BookBookmark.user_id == user_id, BookBookmark.book_id == book_id)
                      .order_by(BookBookmark.created_at.desc())).all()
    return [_bookmark_out(r) for r in rows]


@router.get("/{book_id}/bookmarks")
def list_bookmarks(book_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        book = resolve_book(db, book_id, user.id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"bookmarks": _bookmarks_out(db, user.id, book.id)}


@router.post("/{book_id}/bookmarks", status_code=201)
def add_bookmark(book_id: str, body: BookBookmarkBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        book = resolve_book(db, book_id, user.id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    ch = _validate_chapter(db, book, body.chapter_id)
    bm = BookBookmark(user_id=user.id, book_id=book.id, chapter_id=ch.id if ch else None,
                      chapter_position=body.chapter_position, page_number=body.page_number,
                      position=(body.position or "")[:200], label=(body.label or "").strip()[:300] or
                      (ch.title if ch else (f"Page {body.page_number}" if body.page_number else "Bookmark")),
                      note=body.note or "")
    db.add(bm)
    db.commit()
    db.refresh(bm)
    return _bookmark_out(bm)


@router.delete("/{book_id}/bookmarks/{bookmark_id}")
def delete_bookmark(book_id: str, bookmark_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    bm = db.get(BookBookmark, bookmark_id)
    if not bm or bm.user_id != user.id or bm.book_id != book_id:
        raise HTTPException(status_code=404, detail="Bookmark not found.")
    db.delete(bm)
    db.commit()
    return {"ok": True}


def _highlight_out(h: BookHighlight) -> dict:
    return {"id": h.id, "book_id": h.book_id, "chapter_id": h.chapter_id, "page_number": h.page_number,
            "chapter_position": h.chapter_position, "quote": h.quote, "note": h.note or "", "color": h.color or "gold",
            "created_at": h.created_at.isoformat() + "Z" if h.created_at else None}


def _highlights_out(db: Session, user_id: str, book_id: str) -> list[dict]:
    rows = db.scalars(select(BookHighlight).where(BookHighlight.user_id == user_id, BookHighlight.book_id == book_id)
                      .order_by(BookHighlight.created_at.desc())).all()
    return [_highlight_out(r) for r in rows]


@router.get("/{book_id}/highlights")
def list_highlights(book_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        book = resolve_book(db, book_id, user.id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"highlights": _highlights_out(db, user.id, book.id)}


@router.post("/{book_id}/highlights", status_code=201)
def add_highlight(book_id: str, body: BookHighlightBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        book = resolve_book(db, book_id, user.id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    ch = _validate_chapter(db, book, body.chapter_id)
    quote = body.quote.strip()
    if not quote:
        raise HTTPException(status_code=422, detail="Highlight text is empty.")
    h = BookHighlight(user_id=user.id, book_id=book.id, chapter_id=ch.id if ch else None,
                      page_number=body.page_number, chapter_position=body.chapter_position, quote=quote[:6000],
                      note=(body.note or "")[:4000], color=(body.color or "gold")[:20])
    db.add(h)
    db.commit()
    db.refresh(h)
    return _highlight_out(h)


@router.patch("/{book_id}/highlights/{highlight_id}")
def update_highlight(book_id: str, highlight_id: str, body: BookHighlightUpdateBody,
                     user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    h = db.get(BookHighlight, highlight_id)
    if not h or h.user_id != user.id or h.book_id != book_id:
        raise HTTPException(status_code=404, detail="Highlight not found.")
    if body.note is not None:
        h.note = body.note[:4000]
    if body.color is not None:
        h.color = body.color[:20]
    db.commit()
    return _highlight_out(h)


@router.delete("/{book_id}/highlights/{highlight_id}")
def delete_highlight(book_id: str, highlight_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    h = db.get(BookHighlight, highlight_id)
    if not h or h.user_id != user.id or h.book_id != book_id:
        raise HTTPException(status_code=404, detail="Highlight not found.")
    db.delete(h)
    db.commit()
    return {"ok": True}


def _note_out(n: BookNote) -> dict:
    return {"id": n.id, "book_id": n.book_id, "chapter_id": n.chapter_id, "page_number": n.page_number,
            "chapter_position": n.chapter_position, "quote": n.quote or "", "content": n.content or "",
            "created_at": n.created_at.isoformat() + "Z" if n.created_at else None,
            "updated_at": n.updated_at.isoformat() + "Z" if n.updated_at else None}


def _notes_out(db: Session, user_id: str, book_id: str) -> list[dict]:
    rows = db.scalars(select(BookNote).where(BookNote.user_id == user_id, BookNote.book_id == book_id)
                      .order_by(BookNote.updated_at.desc())).all()
    return [_note_out(r) for r in rows]


@router.get("/{book_id}/notes")
def list_notes(book_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        book = resolve_book(db, book_id, user.id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"notes": _notes_out(db, user.id, book.id)}


@router.post("/{book_id}/notes", status_code=201)
def add_note(book_id: str, body: BookNoteBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        book = resolve_book(db, book_id, user.id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    ch = _validate_chapter(db, book, body.chapter_id)
    content = body.content.strip()
    if not content:
        raise HTTPException(status_code=422, detail="Note text is empty.")
    n = BookNote(user_id=user.id, book_id=book.id, chapter_id=ch.id if ch else None,
                 page_number=body.page_number, chapter_position=body.chapter_position,
                 quote=(body.quote or "")[:4000], content=content[:20000])
    db.add(n)
    db.commit()
    db.refresh(n)
    return _note_out(n)


@router.patch("/{book_id}/notes/{note_id}")
def update_note(book_id: str, note_id: str, body: BookNoteUpdateBody, user: User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    n = db.get(BookNote, note_id)
    if not n or n.user_id != user.id or n.book_id != book_id:
        raise HTTPException(status_code=404, detail="Note not found.")
    if body.content is not None:
        if not body.content.strip():
            raise HTTPException(status_code=422, detail="Note text is empty.")
        n.content = body.content.strip()[:20000]
    if body.quote is not None:
        n.quote = body.quote[:4000]
    n.updated_at = utcnow()
    db.commit()
    return _note_out(n)


@router.delete("/{book_id}/notes/{note_id}")
def delete_note(book_id: str, note_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    n = db.get(BookNote, note_id)
    if not n or n.user_id != user.id or n.book_id != book_id:
        raise HTTPException(status_code=404, detail="Note not found.")
    db.delete(n)
    db.commit()
    return {"ok": True}


# ---- AI Book Assistant ----

async def _book_or_404(db: Session, user: User, book_id: str) -> Book:
    try:
        return resolve_book(db, book_id, user.id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/{book_id}/ai/ask")
async def ai_ask(book_id: str, body: BookAskBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    book = await _book_or_404(db, user, book_id)
    _validate_chapter(db, book, body.chapter_id)
    mode = body.mode if body.mode in ("ask", "explain", "discussion") else "ask"
    return await book_ai.ask_book(db, user, book, body.question, chapter_id=body.chapter_id, mode=mode)


@router.post("/{book_id}/ai/summary")
async def ai_summary(book_id: str, body: BookSummarizeBody, user: User = Depends(get_current_user),
                     db: Session = Depends(get_db)):
    book = await _book_or_404(db, user, book_id)
    _validate_chapter(db, book, body.chapter_id)
    try:
        return await book_ai.summarize_book(db, user, book, body.chapter_id)
    except BookContentUnavailable as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/{book_id}/ai/explain")
async def ai_explain(book_id: str, body: BookExplainBody, user: User = Depends(get_current_user),
                     db: Session = Depends(get_db)):
    book = await _book_or_404(db, user, book_id)
    _validate_chapter(db, book, body.chapter_id)
    try:
        return await book_ai.explain_passage(db, user, book, body.passage, chapter_id=body.chapter_id,
                                             page_number=body.page_number)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/{book_id}/ai/discussion")
async def ai_discussion(book_id: str, body: BookDiscussionBody, user: User = Depends(get_current_user),
                        db: Session = Depends(get_db)):
    book = await _book_or_404(db, user, book_id)
    _validate_chapter(db, book, body.chapter_id)
    if body.mode not in ("auto", "ollama", "extractive"):
        raise HTTPException(status_code=422, detail="Mode must be auto, ollama or extractive.")
    try:
        return await book_ai.discussion_questions(db, user, book, chapter_id=body.chapter_id, count=body.count,
                                                  prefer=body.mode)
    except BookContentUnavailable as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        from ..services.ai import AIUnavailable, AIOutputError
        if isinstance(exc, (AIUnavailable, AIOutputError)):
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        raise


@router.post("/{book_id}/ai/flashcards", status_code=201)
async def ai_flashcards(book_id: str, body: BookStudyBody, user: User = Depends(get_current_user),
                        db: Session = Depends(get_db)):
    book = await _book_or_404(db, user, book_id)
    _validate_chapter(db, book, body.chapter_id)
    if body.mode not in ("auto", "ollama", "extractive"):
        raise HTTPException(status_code=422, detail="Mode must be auto, ollama or extractive.")
    from ..services.ai import AIOutputError, AIUnavailable
    try:
        return await book_ai.make_book_cards(db, user, book, chapter_id=body.chapter_id, passage=body.passage,
                                             count=body.count, prefer=body.mode)
    except BookContentUnavailable as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except AIUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AIOutputError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/{book_id}/ai/quiz", status_code=201)
async def ai_quiz(book_id: str, body: BookStudyBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    book = await _book_or_404(db, user, book_id)
    _validate_chapter(db, book, body.chapter_id)
    if body.mode not in ("auto", "ollama", "extractive"):
        raise HTTPException(status_code=422, detail="Mode must be auto, ollama or extractive.")
    from ..services.ai import AIOutputError, AIUnavailable
    try:
        return await book_ai.make_book_quiz(db, user, book, chapter_id=body.chapter_id, count=body.count,
                                            prefer=body.mode)
    except BookContentUnavailable as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except AIUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AIOutputError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
