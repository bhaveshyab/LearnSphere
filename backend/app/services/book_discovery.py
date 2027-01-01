"""Live book discovery across real external catalogues.

Providers:
- Open Library (search.json): real metadata, borrowing on openlibrary.org.
- Project Gutenberg (gutendex.com): public-domain full text with EPUB links.
- Google Books (googleapis.com/books/v1): metadata; may be rate-limited (HTTP 429).
- Internet Archive (advancedsearch.php): real items with details/borrow links.

Results are cached for a short time, de-duplicated by normalised title and author,
and every result gets an honest availability label.
"""
from __future__ import annotations

import re
import threading
import time
from typing import Any
from urllib.parse import quote_plus

import httpx

from .books import availability_of

HEADERS = {"User-Agent": "LearnSphere/1.0 (book discovery)"}
TIMEOUT = 10.0
CACHE_TTL = 300.0  # seconds
CACHE_MAX = 256
PROVIDER_PRIORITY = {"full_text": 4, "public_domain_epub": 3, "borrow": 2, "metadata_only": 1}

_cache: dict[str, tuple[float, Any]] = {}
_lock = threading.Lock()


class ProviderError(RuntimeError):
    def __init__(self, message: str, *, rate_limited: bool = False):
        super().__init__(message)
        self.rate_limited = rate_limited


def _cache_get(key: str) -> Any | None:
    with _lock:
        item = _cache.get(key)
        if not item:
            return None
        ts, val = item
        if time.time() - ts > CACHE_TTL:
            _cache.pop(key, None)
            return None
        return val


def _cache_set(key: str, val: Any) -> None:
    with _lock:
        if len(_cache) >= CACHE_MAX:
            oldest = sorted(_cache.items(), key=lambda kv: kv[1][0])[: CACHE_MAX // 4]
            for k, _ in oldest:
                _cache.pop(k, None)
        _cache[key] = (time.time(), val)


def clear_cache() -> None:
    with _lock:
        _cache.clear()


def norm_title(title: str) -> str:
    raw = (title or "").lower()
    raw = re.sub(r"\.(pdf|epub|txt|mobi|azw3?)\b", " ", raw)
    raw = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", raw)  # remove upload noise like ( PDFDrive ) or ( Z Library )
    raw = re.sub(r"\s+by\s+[^,]+$", " ", raw)  # "Atomic Habits By James Clear"
    s = re.sub(r"[^a-z0-9 ]+", " ", raw)
    s = re.sub(r"^(the|a|an) ", "", s.strip())
    return re.sub(r"\s+", " ", s)[:120]


def norm_author(author: str) -> str:
    author = (author or "").strip()
    if not author or author.lower() == "unknown author":
        return ""
    part = author.split(",")[0].strip() if "," in author else author.split()[-1]
    return re.sub(r"[^a-z]+", "", part.lower())


def dedupe_key(title: str, author: str) -> str:
    return f"{norm_title(title)}|{norm_author(author)}"


def _get_json(url: str, params: dict | None = None) -> dict:
    try:
        r = httpx.get(url, params=params, timeout=TIMEOUT, headers=HEADERS, follow_redirects=True)
    except httpx.TimeoutException as exc:
        raise ProviderError("The provider took too long to answer.") from exc
    except Exception as exc:
        raise ProviderError(f"The provider is not reachable ({type(exc).__name__}).") from exc
    if r.status_code == 429:
        raise ProviderError("The provider asked us to slow down (rate limit). Try again soon.", rate_limited=True)
    if r.status_code >= 500:
        raise ProviderError(f"The provider has a server problem (HTTP {r.status_code}).")
    if r.status_code >= 400:
        raise ProviderError(f"The provider refused the request (HTTP {r.status_code}).")
    try:
        return r.json()
    except Exception as exc:
        raise ProviderError("The provider sent an unreadable response.") from exc


def _result(*, provider: str, source_id: str, title: str, author: str, year: int | None,
            cover_url: str | None, page_count: int = 0, description: str = "",
            availability: str, external_url: str, borrow_url: str | None = None,
            purchase_url: str | None = None, download_url: str | None = None,
            subjects: list[str] | None = None, rating: float | None = None) -> dict:
    avail = availability_of(availability)
    return {
        "provider": provider, "source_id": str(source_id), "title": title, "author": author or "Unknown author",
        "publication_year": year, "cover_url": cover_url, "page_count": page_count or 0,
        "description": (description or "")[:1200], "availability": avail,
        "external_url": external_url, "borrow_url": borrow_url, "purchase_url": purchase_url,
        "download_url": download_url, "subjects": (subjects or [])[:6], "rating": rating,
        "work_key": None, "already_in_catalog": False, "book_id": None, "also_on": [],
    }


# ---------------------------------------------------------------------------
# Providers
# ---------------------------------------------------------------------------

def search_open_library(query: str, page: int, limit: int) -> tuple[list[dict], int]:
    data = _get_json("https://openlibrary.org/search.json", {
        "q": query[:150], "page": page, "limit": limit,
        "fields": "key,title,author_name,first_publish_year,cover_i,number_of_pages_median,ebook_access,ia,"
                  "subject,first_sentence,ratings_average,ratings_count",
    })
    docs = data.get("docs") or []
    total = int(data.get("numFound") or len(docs))
    out = []
    for d in docs:
        key = d.get("key")
        title = (d.get("title") or "").strip()
        if not key or not title:
            continue
        author = (d.get("author_name") or ["Unknown author"])[0]
        ebook_access = (d.get("ebook_access") or "").lower()
        has_borrow = ebook_access == "borrowable"
        first = (d.get("first_sentence") or [""])[0]
        subjects = [str(s) for s in (d.get("subject") or [])][:6]
        desc = f"Opening line: “{str(first).strip()}”" if first else (
            "Subjects: " + "; ".join(subjects[:4]) if subjects else "")
        item = _result(
            provider="openlibrary", source_id=key.replace("/works/", ""), title=title, author=author,
            year=d.get("first_publish_year"), page_count=int(d.get("number_of_pages_median") or 0),
            cover_url=f"https://covers.openlibrary.org/b/id/{d['cover_i']}-M.jpg" if d.get("cover_i") else None,
            description=desc, availability="borrow" if has_borrow else "metadata_only",
            external_url=f"https://openlibrary.org{key}",
            borrow_url=f"https://openlibrary.org{key}",
            purchase_url="https://bookshop.org/search?keywords=" + quote_plus(f"{title} {author}"),
            subjects=subjects, rating=d.get("ratings_average"),
        )
        item["work_key"] = key
        out.append(item)
    return out, total


def search_gutenberg(query: str, page: int, limit: int) -> tuple[list[dict], int]:
    data = _get_json("https://gutendex.com/books/", {"search": query[:150], "page": page})
    books = data.get("results") or []
    total = int(data.get("count") or len(books))
    out = []
    for b in books:
        gid = b.get("id")
        title = (b.get("title") or "").strip()
        if not gid or not title:
            continue
        authors = b.get("authors") or []
        author = authors[0].get("name") if authors and isinstance(authors[0], dict) else "Unknown author"
        formats = b.get("formats") or {}
        epub = formats.get("application/epub+zip")
        pdf = None
        for k, v in formats.items():
            if v and "pdf" in k.lower() and "image" not in k.lower():
                pdf = v
                break
        dl = epub or pdf
        subs = [str(s) for s in (b.get("subjects") or [])][:6]
        item = _result(
            provider="gutenberg", source_id=str(gid), title=title, author=author or "Unknown author",
            year=None, cover_url=formats.get("image/jpeg"),
            description=("Subjects: " + "; ".join(subs[:4])) if subs else "Public-domain book from Project Gutenberg.",
            availability="public_domain_epub" if dl else "metadata_only",
            external_url=f"https://www.gutenberg.org/ebooks/{gid}", download_url=dl,
            subjects=subs,
        )
        out.append(item)
    return out, total


def search_google_books(query: str, page: int, limit: int) -> tuple[list[dict], int]:
    start = (page - 1) * limit
    data = _get_json("https://www.googleapis.com/books/v1/volumes", {
        "q": query[:150], "startIndex": start, "maxResults": limit, "printType": "books",
    })
    items = data.get("items") or []
    total = int(data.get("totalItems") or len(items))
    out = []
    for it in items:
        vi = it.get("volumeInfo") or {}
        title = (vi.get("title") or "").strip()
        if not title:
            continue
        authors = vi.get("authors") or []
        sale = (it.get("saleInfo") or {})
        access = (it.get("accessInfo") or {})
        view_link = vi.get("infoLink") or (it.get("volumeInfo") or {}).get("canonicalVolumeLink")
        is_public = access.get("viewability") == "ALL_PAGES" and access.get("publicDomain")
        item = _result(
            provider="googlebooks", source_id=str(it.get("id") or ""), title=title,
            author=(authors[0] if authors else "Unknown author"),
            year=int(str(vi.get("publishedDate") or "")[:4]) if str(vi.get("publishedDate") or "")[:4].isdigit() else None,
            cover_url=(vi.get("imageLinks") or {}).get("thumbnail"),
            page_count=int(vi.get("pageCount") or 0),
            description=vi.get("description") or "",
            availability="public_domain_epub" if is_public else "metadata_only",
            external_url=view_link or "https://books.google.com/",
            purchase_url=(sale.get("buyLink") if sale.get("saleability") == "FOR_SALE" else
                          "https://bookshop.org/search?keywords=" + quote_plus(f"{title} {authors[0] if authors else ''}")),
            subjects=vi.get("categories") or [], rating=vi.get("averageRating"),
        )
        out.append(item)
    return out, total


def search_internet_archive(query: str, page: int, limit: int) -> tuple[list[dict], int]:
    safe_q = re.sub(r'["\\()]', " ", query)[:120].strip()
    if not safe_q:
        return [], 0
    ia_q = f'title:({safe_q}) AND mediatype:texts'
    data = _get_json("https://archive.org/advancedsearch.php", {
        "q": ia_q,         "fl[]": ["identifier", "title", "creator", "year", "date", "description", "subject",
                            "downloads", "collection", "licenseurl", "imagecount", "access-restricted-item"],
        "rows": limit, "page": page, "sort[]": "downloads desc", "output": "json",
    })
    resp = data.get("response") or {}
    docs = resp.get("docs") or []
    total = int(resp.get("numFound") or len(docs))
    out = []
    for d in docs:
        ident = d.get("identifier")
        title = d.get("title")
        if isinstance(title, list):
            title = title[0] if title else ""
        title = str(title or "").strip()
        if not ident or not title:
            continue
        creator = d.get("creator")
        if isinstance(creator, list):
            creator = creator[0] if creator else ""
        subjects = d.get("subject")
        if isinstance(subjects, str):
            subjects = [s.strip() for s in subjects.split(";") if s.strip()]
        elif not isinstance(subjects, list):
            subjects = []
        coll = d.get("collection")
        coll = coll if isinstance(coll, list) else ([coll] if coll else [])
        restricted = any(
            str(c).lower() in ("inlibrary", "printdisabled", "lending", "borrowable", "acs", "uhls")
            for c in coll) or bool(d.get("access_restricted_item") is True or str(d.get("access-restricted-item")).lower() == "true")
        year = d.get("year")
        try:
            year = int(str(year)[:4]) if year else None
        except Exception:
            year = None
        # Only show a direct download link when the item is clearly public domain:
        # - a public-domain / Creative Commons license URL, or
        # - a Project Gutenberg / Americana library collection,
        # AND the item is not restricted, AND it is old enough to be public domain in the US
        # (works published in 1930 or earlier are public domain in the US as of 2026).
        # Community uploads (for example "opensource") are NOT proof of public domain.
        lic = str(d.get("licenseurl") or "").lower()
        license_is_pd = bool(lic) and any(
            k in lic for k in ("publicdomain", "creativecommons.org/publicdomain", "creativecommons.org/licenses/by/",
                               "creativecommons.org/licenses/by-sa/", "creativecommons.org/zero", "cc0"))
        trusted_collection = any(str(c).lower() in ("gutenberg", "americana") for c in coll)
        old_enough = year is not None and year <= 1930
        public = (not restricted) and (
            (license_is_pd and (old_enough or "publicdomain" in lic or "zero" in lic or "cc0" in lic)) or
            (trusted_collection and old_enough))
        public_download = f"https://archive.org/download/{ident}/" if public else None
        desc = d.get("description")
        if isinstance(desc, list):
            desc = " ".join(str(x) for x in desc)
        desc = re.sub(r"<[^>]+>", " ", str(desc or ""))
        item = _result(
            provider="internetarchive", source_id=str(ident), title=title,
            author=str(creator or "Unknown author"), year=year,
            cover_url=f"https://archive.org/services/img/{ident}", page_count=int(d.get("imagecount") or 0),
            description=re.sub(r"\s+", " ", desc).strip(),
            availability="public_domain_epub" if public else "metadata_only",
            external_url=f"https://archive.org/details/{ident}",
            borrow_url=f"https://openlibrary.org/search?q={quote_plus(title)}",
            purchase_url="https://bookshop.org/search?keywords=" + quote_plus(f"{title} {creator or ''}"),
            download_url=public_download,
            subjects=[str(s) for s in subjects][:6],
        )
        out.append(item)
    return out, total


PROVIDERS: dict[str, tuple[str, Any]] = {
    "openlibrary": ("Open Library", search_open_library),
    "gutenberg": ("Project Gutenberg", search_gutenberg),
    "googlebooks": ("Google Books", search_google_books),
    "internetarchive": ("Internet Archive", search_internet_archive),
}


# ---------------------------------------------------------------------------
# Unified live search with cache, dedupe and graceful failure handling
# ---------------------------------------------------------------------------

def live_search(query: str, page: int = 1, limit: int = 20, provider: str = "all",
                extra_providers: list[tuple[str, list[dict]]] | None = None) -> dict:
    """Search real external providers. Returns a unified, paginated, de-duplicated list."""
    query = (query or "").strip()
    page = max(1, page)
    limit = max(1, min(40, limit))
    chosen = list(PROVIDERS) if provider in ("all", "", None) else [provider]
    chosen = [p for p in chosen if p in PROVIDERS]
    statuses: list[dict] = []
    pooled: list[dict] = []
    totals: dict[str, int] = {}

    multi = len(chosen) > 1
    # A fixed pool size keeps page slices stable across pages and is cached per query.
    fetch_page = 1 if multi else page
    fetch_limit = 40 if multi else limit

    def run(name: str) -> tuple[str, list[dict] | None, int, dict]:
        label, fn = PROVIDERS[name]
        key = f"{name}:{query.lower()}:{fetch_page}:{fetch_limit}"
        cached = _cache_get(key)
        if cached is not None:
            return name, cached["items"], cached["total"], {"provider": name, "name": label, "ok": True, "cached": True}
        try:
            items, total = fn(query, fetch_page, fetch_limit)
            _cache_set(key, {"items": items, "total": total})
            return name, items, total, {"provider": name, "name": label, "ok": True, "cached": False}
        except ProviderError as exc:
            return name, None, 0, {"provider": name, "name": label, "ok": False,
                                   "rate_limited": bool(exc.rate_limited), "error": str(exc)}
        except Exception as exc:  # never break the whole search because of one provider
            return name, None, 0, {"provider": name, "name": label, "ok": False,
                                   "rate_limited": False, "error": f"Unexpected error ({type(exc).__name__})."}

    if chosen:
        with_threads = []
        threads = []
        for name in chosen:
            t = threading.Thread(target=lambda n=name: with_threads.append(run(n)))
            t.start()
            threads.append(t)
        for t in threads:
            t.join(timeout=TIMEOUT + 4)
        by_name = {r[0]: r for r in with_threads}
        for name in chosen:
            r = by_name.get(name)
            label = PROVIDERS[name][0]
            if not r:
                statuses.append({"provider": name, "name": label, "ok": False, "rate_limited": False,
                                 "error": "The provider took too long to answer."})
                continue
            _, items, total, status = r
            statuses.append(status)
            if items is not None:
                pooled.extend(items)
                totals[name] = total
    # `pooled` is built in the fixed provider order above, so merged order (and page slices) are stable.

    # Merge results from all providers by normalised title + author.
    merged: dict[str, dict] = {}
    order: list[str] = []
    for item in pooled:
        k = dedupe_key(item["title"], item["author"])
        if not k.strip("|"):
            k = f"{item['provider']}:{item['source_id']}"
        elif k.endswith("|"):
            # Unknown author: dedupe by normalised title only so upload noise collapses into one row.
            k = k.rstrip("|") + "|unknown"
        cur = merged.get(k)
        if not cur:
            merged[k] = item
            order.append(k)
            continue
        # Same book on another provider: keep the one with the best availability.
        if PROVIDER_PRIORITY.get(item["availability"]["type"], 0) > PROVIDER_PRIORITY.get(cur["availability"]["type"], 0):
            item["also_on"] = cur.get("also_on", []) + [cur["provider"]]
            merged[k] = item
        elif item["provider"] not in cur.get("also_on", []) and item["provider"] != cur["provider"]:
            cur["also_on"].append(item["provider"])

    results = [merged[k] for k in order]
    # Put borrowable/readable books before metadata-only ones, keep provider order otherwise.
    results.sort(key=lambda r: -PROVIDER_PRIORITY.get(r["availability"]["type"], 0))
    if multi:
        total = len(results)
        start = (page - 1) * limit
        page_items = results[start:start + limit]
        pages = max(1, (total + limit - 1) // limit) if total else 0
    elif len(chosen) == 1:
        only = chosen[0]
        total = totals.get(only, len(results))
        page_items = results[:limit]
        pages = max(1, (total + limit - 1) // limit) if total else 0
    else:
        total, page_items, pages = 0, [], 0
    ok_count = sum(1 for s in statuses if s["ok"])
    return {
        "query": query, "page": page, "limit": limit, "provider": provider,
        "results": page_items, "total": total,
        "pages": pages,
        "providers": statuses,
        "partial": bool(statuses) and 0 < ok_count < len(statuses),
        "all_failed": bool(statuses) and ok_count == 0,
        "cached_seconds": int(CACHE_TTL),
    }
