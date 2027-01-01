"""Fetch real Self-help book metadata from Project Gutenberg and Open Library.

Output: app/services/data/selfhelp_seed.json
- Project Gutenberg entries (from the official pg_catalog.csv) are public-domain books
  with a verified EPUB download link (full text readable in LearnSphere).
- Open Library entries are real metadata from the Open Library search API.
  Copyrighted books stay metadata-only, with real borrowing / bookstore links.

Run from the backend folder:
    ../.venv/Scripts/python.exe scripts/fetch_selfhelp_seed.py
"""
from __future__ import annotations

import csv
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote_plus

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.services.books_catalog import SELF_HELP_SUBCATEGORIES, guess_subcategory  # noqa: E402

HERE = Path(__file__).resolve().parent
CSV_PATH = HERE / "pg_catalog.csv"
OUT = HERE.parent / "app" / "services" / "data" / "selfhelp_seed.json"
OTHER_SEED = HERE.parent / "app" / "services" / "data" / "books_seed.json"
HEADERS = {"User-Agent": "LearnSphere/1.0 (educational book catalog)"}

# Gutenberg subjects / bookshelves / title words that belong to Self-help.
# Self-help subject phrases (matched against real Gutenberg subject entries, not fiction).
GUT_TERMS = [
    "self-help", "self help", "conduct of life", "success", "habit", "motivational", "self-actualization",
    "self-realization", "personal development", "time management", "emotional intelligence", "self-esteem",
    "confidence", "leadership", "mindfulness", "meditation", "mental health", "finance, personal",
    "personal finance", "critical thinking", "decision making", "interpersonal relations", "rhetoric",
    "persuasion", "public speaking", "logic", "reasoning", "ethics", "psychology, applied", "happiness",
    "self-culture", "self-reliance", "concentration", "willpower", "character building", "moral character",
    "business", "vocational guidance", "life skills", "self-confidence", "self improvement", "money", "wealth",
    "thrift", "management", "executive ability", "mind and body", "new thought", "personal conduct",
]
GUT_BAD_SUBJECT = ["fiction", "juvenile", "drama", "poetry", "plays", "comic", "wit and humor", "periodicals",
                   "legendary character", "characters", "literary", "biography", "history"]
GUT_BAD_SHELF = ["novels", "children", "science fiction", "fantasy", "horror", "mystery", "poetry", "drama", "comic"]
GUT_EXCLUDE_TITLE = ["dictionary", "encyclopedia", "catalog", "catalogue", "report of", "annual report", "complete works",
                     "atomic", "suffrage", "volume", "part ", "essays and", "sermon", "wedding", "marriage", "sherlock",
                     "finger", "poems", "novel", "history of"]

GUT_LIMIT = 90
OL_PER_SUB = 11


def norm(text: str) -> str:
    s = re.sub(r"[^a-z0-9 ]+", " ", (text or "").lower())
    s = re.sub(r"^(the|a|an) ", "", s.strip())
    return re.sub(r"\s+", " ", s)[:120]


def surname(author: str) -> str:
    author = (author or "").strip()
    if not author:
        return ""
    first = author.split(",")[0].strip() if "," in author else author.split()[-1]
    return norm(first)


def key_of(title: str, author: str) -> tuple[str, str]:
    return norm(title), surname(author)


def clean_author(raw: str) -> str:
    raw = (raw or "").split(";")[0].strip()
    if not raw or raw.lower() in ("various", "unknown", "anonymous"):
        return "Unknown author"
    parts = [p.strip() for p in raw.split(",")]
    if len(parts) >= 2 and parts[0] and parts[1]:
        return f"{parts[1]} {parts[0]}"
    return raw


def base_title(title: str) -> str:
    t = re.split(r"\s+[—:-]\s+|\r|\n|, Complete|, Volume", title or "")[0]
    return norm(t)[:60]


def epub_urls(gid: int) -> list[str]:
    return [f"https://www.gutenberg.org/ebooks/{gid}.epub3.images",
            f"https://www.gutenberg.org/ebooks/{gid}.epub.images"]


def fetch_gutenberg(existing: set[tuple[str, str]]) -> list[dict]:
    if not CSV_PATH.exists():
        raise SystemExit(f"Missing {CSV_PATH}")
    solved = set(existing)
    seen_base: set[str] = set()
    author_count: dict[str, int] = {}
    candidates: list[dict] = []
    with CSV_PATH.open(encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            if (row.get("Type") or "").strip() != "Text":
                continue
            if "en" not in (row.get("Language") or "").lower().split(";"):
                continue
            title = re.sub(r"\s+", " ", (row.get("Title") or "").replace("\r", " ").replace("\n", " ")).strip()
            if not title or any(x in title.lower() for x in GUT_EXCLUDE_TITLE):
                continue
            subjects = [s.strip() for s in (row.get("Subjects") or "").split(";") if s.strip()]
            shelves = [s.strip() for s in (row.get("Bookshelves") or "").split(";") if s.strip()]
            if any(b in " ; ".join(shelves).lower() for b in GUT_BAD_SHELF):
                continue
            hits = 0
            for s in subjects:
                sl = s.lower()
                if any(b in sl for b in GUT_BAD_SUBJECT):
                    continue
                if any(t in sl for t in GUT_TERMS):
                    hits += 1
            if hits == 0:
                continue
            author = clean_author(row.get("Authors") or "")
            k = key_of(title, author)
            bt = f"{base_title(title)}|{surname(author)}"
            if k in solved or bt in seen_base or author_count.get(surname(author), 0) >= 2:
                continue
            sub = guess_subcategory(title, subjects + shelves)
            if not sub:
                continue
            gid = (row.get("Text#") or "").strip()
            if not gid.isdigit():
                continue
            seen_base.add(bt)
            solved.add(k)
            author_count[surname(author)] = author_count.get(surname(author), 0) + 1
            candidates.append({"gid": int(gid), "title": title, "author": author, "subjects": subjects,
                               "shelves": shelves, "subcategory": sub, "hits": hits,
                               "issued": (row.get("Issued") or "")[:4]})
    candidates.sort(key=lambda p: (-p["hits"], -p["gid"]))
    picks = candidates[:GUT_LIMIT]
    print(f"Gutenberg candidates: {len(candidates)}, picked: {len(picks)}")

    def verify(p: dict) -> dict | None:
        gid = p["gid"]
        dl = None
        try:
            with httpx.Client(headers=HEADERS, follow_redirects=True, timeout=25) as client:
                for url in epub_urls(gid):
                    r = client.head(url)
                    if r.status_code == 200:
                        dl = url
                        break
                if not dl:
                    return None
                cover = f"https://www.gutenberg.org/cache/epub/{gid}/pg{gid}.cover.medium.jpg"
                cr = client.head(cover)
                cover_url = cover if cr.status_code == 200 else None
        except Exception:
            return None
        year = None
        m = re.search(r"(\d{4})", p.get("issued") or "")
        if m and int(m.group(1)) > 1000:
            year = int(m.group(1))
        subs = p["subjects"][:4] or p["shelves"][:3]
        desc = "A public-domain edition from Project Gutenberg."
        if subs:
            desc += " Subjects: " + "; ".join(subs) + "."
        tags = ["self-help", p["subcategory"].replace("-", " ")] + p["shelves"][:3] + p["subjects"][:4]
        out_tags: list[str] = []
        for t in tags:
            t = t.strip()[:60]
            if t and t.lower() not in [x.lower() for x in out_tags]:
                out_tags.append(t)
        return {
            "source": "gutenberg", "source_id": str(gid), "slug": f"gutenberg-{gid}",
            "title": p["title"][:300], "author": p["author"][:200], "description": desc[:1200],
            "category": "self-help-and-personal-development", "subcategory": p["subcategory"],
            "publication_year": year, "page_count": 0, "language": "en", "cover_url": cover_url,
            "source_url": f"https://www.gutenberg.org/ebooks/{gid}", "download_url": dl,
            "format": "epub", "rights": "public_domain", "can_host_full_text": True,
            "is_adult": False, "tags": out_tags[:12],
            "open_library_key": None, "borrow_url": None, "purchase_url": None,
            "is_staff_pick": False, "is_bestseller": False, "is_hidden_gem": False,
            "external_rating": None, "external_rating_count": 0,
        }

    with ThreadPoolExecutor(max_workers=8) as pool:
        verified = [x for x in pool.map(verify, picks) if x]
    print(f"Gutenberg verified with EPUB: {len(verified)}")
    return verified


def fetch_ol_work(client: httpx.Client, key: str) -> dict:
    try:
        r = client.get(f"https://openlibrary.org{key}.json")
        if r.status_code == 200:
            return r.json()
    except Exception:
        pass
    return {}


def fetch_openlibrary(existing: set[tuple[str, str]]) -> list[dict]:
    seen = set(existing)
    cands: list[dict] = []
    fields = ("key,title,author_name,first_publish_year,cover_i,number_of_pages_median,ebook_access,ia,"
              "subject,first_sentence,ratings_average,ratings_count,edition_count")
    with httpx.Client(headers=HEADERS, follow_redirects=True, timeout=30) as client:
        for sub in SELF_HELP_SUBCATEGORIES:
            try:
                r = client.get("https://openlibrary.org/search.json",
                               params={"q": f"{sub['ol_query']} language:eng", "limit": 30, "fields": fields})
                r.raise_for_status()
                docs = r.json().get("docs") or []
            except Exception as exc:
                print(f"Open Library query failed for {sub['slug']}: {type(exc).__name__}")
                time.sleep(1.0)
                continue
            taken = 0
            for d in docs:
                if taken >= OL_PER_SUB:
                    break
                key = d.get("key")
                title = (d.get("title") or "").strip()
                if not key or not title or not key.startswith("/works/"):
                    continue
                authors = d.get("author_name") or []
                if not authors:
                    continue
                author = str(authors[0]).strip()
                k = key_of(title, author)
                if k in seen:
                    continue
                seen.add(k)
                cands.append({"doc": d, "key": key, "title": title, "author": author,
                              "subcategory": sub["slug"]})
                taken += 1
            print(f"OL {sub['slug']}: {taken}")
            time.sleep(0.3)

    def build(c: dict) -> dict:
        d = c["doc"]
        key = c["key"]
        title = c["title"][:300]
        author = c["author"][:200]
        subjects = [str(s).strip() for s in (d.get("subject") or []) if str(s).strip()]
        work: dict = {}
        try:
            with httpx.Client(headers=HEADERS, follow_redirects=True, timeout=20) as client:
                work = fetch_ol_work(client, key)
        except Exception:
            work = {}
        desc = work.get("description")
        if isinstance(desc, dict):
            desc = desc.get("value")
        desc = re.sub(r"\s+", " ", str(desc or "")).strip()
        first = (d.get("first_sentence") or [""])[0]
        if not desc and first:
            desc = f"Opening line: “{str(first).strip()}”"
        if not desc:
            year_s = str(d.get("first_publish_year") or "")
            desc = (f"First published in {year_s}. " if year_s else "")
            desc += ("Subjects include " + "; ".join(subjects[:4]).lower() + "." if subjects else
                     "Metadata from Open Library.")
        desc += " Metadata and cover from Open Library. LearnSphere does not host the full text of this book; use the borrow or bookstore link for a legal copy."
        year = d.get("first_publish_year")
        cover = f"https://covers.openlibrary.org/b/id/{d['cover_i']}-L.jpg" if d.get("cover_i") else None
        ebook_access = (d.get("ebook_access") or "").lower()
        borrowable = ebook_access == "borrowable"
        tags = [s[:60] for s in subjects[:6]]
        if borrowable:
            tags.append("_borrowable")
        rating = d.get("ratings_average")
        rating_count = int(d.get("ratings_count") or 0)
        return {
            "source": "openlibrary", "source_id": key.replace("/works/", ""),
            "slug": "ol-" + key.replace("/works/", "").lower(),
            "title": title, "author": author, "description": desc[:1600],
            "category": "self-help-and-personal-development", "subcategory": c["subcategory"],
            "publication_year": year if isinstance(year, int) else None,
            "page_count": int(d.get("number_of_pages_median") or 0), "language": "en",
            "cover_url": cover, "source_url": f"https://openlibrary.org{key}", "download_url": None,
            "format": "none", "rights": "external", "can_host_full_text": False,
            "is_adult": False, "tags": tags[:8], "open_library_key": key,
            "borrow_url": f"https://openlibrary.org{key}",
            "purchase_url": "https://bookshop.org/search?keywords=" + quote_plus(f"{title} {author}"),
            "is_staff_pick": False, "is_bestseller": False, "is_hidden_gem": False,
            "external_rating": round(float(rating), 2) if rating and rating_count else None,
            "external_rating_count": rating_count,
        }

    with ThreadPoolExecutor(max_workers=10) as pool:
        built = list(pool.map(build, cands))
    print(f"Open Library built: {len(built)}")
    return built


def main() -> None:
    existing: set[tuple[str, str]] = set()
    if OTHER_SEED.exists():
        try:
            for it in json.loads(OTHER_SEED.read_text(encoding="utf-8")):
                existing.add(key_of(it.get("title") or "", it.get("author") or ""))
        except Exception:
            pass
    previous: list[dict] = []
    if OUT.exists():
        try:
            previous = json.loads(OUT.read_text(encoding="utf-8"))
        except Exception:
            previous = []
    prev_ol = [x for x in previous if x.get("source") == "openlibrary"]
    gutenberg = fetch_gutenberg(existing)
    for g in gutenberg:
        existing.add(key_of(g["title"], g["author"]))
    if "--gutenberg-only" in sys.argv and prev_ol:
        openlibrary = [x for x in prev_ol if key_of(x["title"], x["author"]) not in existing]
        print(f"Reused previous Open Library entries: {len(openlibrary)}")
    else:
        openlibrary = fetch_openlibrary(existing)
    items = gutenberg + openlibrary
    OUT.write_text(json.dumps(items, indent=1, ensure_ascii=False), encoding="utf-8")
    by_sub: dict[str, int] = {}
    for it in items:
        by_sub[it["subcategory"]] = by_sub.get(it["subcategory"], 0) + 1
    print(f"Wrote {len(items)} items to {OUT}")
    print("By subcategory:", json.dumps(by_sub, indent=1))
    print(f"Full text (Gutenberg EPUB): {len(gutenberg)}; metadata-only/borrow: {len(openlibrary)}")


if __name__ == "__main__":
    main()
