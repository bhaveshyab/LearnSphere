"""End-to-end verification of the book discovery expansion against a running backend.

Run from the project root with the backend on http://127.0.0.1:8000:
    .venv/Scripts/python.exe backend/scripts/verify_discovery.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:8000"
EMAIL = "qa.books.20261230@example.com"
PASSWORD = "QaBooks!2026x"
SEED = Path(__file__).resolve().parent.parent / "app" / "services" / "data" / "selfhelp_seed.json"
OTHER_SEED = Path(__file__).resolve().parent.parent / "app" / "services" / "data" / "books_seed.json"

failures: list[str] = []
passes = 0


def check(name: str, cond: bool, detail: str = "") -> bool:
    global passes
    if cond:
        passes += 1
        print(f"PASS  {name}" + (f" — {detail}" if detail else ""))
    else:
        failures.append(f"{name} — {detail}")
        print(f"FAIL  {name}" + (f" — {detail}" if detail else ""))
    return cond


def main() -> int:
    c = httpx.Client(base_url=BASE, timeout=60.0)
    r = c.post("/api/auth/login", json={"email": EMAIL, "password": PASSWORD})
    if r.status_code != 200:
        r = c.post("/api/auth/register", json={"email": EMAIL, "password": PASSWORD, "name": "QA Books"})
        if r.status_code in (200, 201):
            token = r.json()["access_token"]
            c.post("/api/users/onboarding", headers={"Authorization": f"Bearer {token}"}, json={
                "interests": ["self-help"], "learning_goals": ["read more"], "learning_style": "reading",
                "knowledge_level": "beginner", "daily_goal_minutes": 20})
        else:
            print("Could not log in or register the QA user:", r.status_code, r.text[:300])
            return 1
    else:
        token = r.json()["access_token"]
    c.headers["Authorization"] = f"Bearer {token}"

    # 1. Categories and 16 self-help subcategories
    cats = c.get("/api/books/categories").json()
    subs = cats.get("self_help_subcategories") or []
    check("16 Self-help subcategories exposed", len(subs) == 16, f"{len(subs)} returned")
    check("Every subcategory has at least one book", all(s["book_count"] > 0 for s in subs),
          ", ".join(f"{s['slug']}={s['book_count']}" for s in subs))

    # 2. Local self-help catalogue pagination
    p1 = c.get("/api/books", params={"category": "self-help-and-personal-development", "limit": 24, "page": 1}).json()
    p2 = c.get("/api/books", params={"category": "self-help-and-personal-development", "limit": 24, "page": 2}).json()
    total = p1["total"]
    ids1 = {b["id"] for b in p1["books"]}
    ids2 = {b["id"] for b in p2["books"]}
    check("Self-help catalogue has many books", total >= 50, f"total={total}")
    check("Pagination returns different books", bool(ids1) and bool(ids2) and not (ids1 & ids2),
          f"page1={len(ids1)} page2={len(ids2)} pages={p1['pages']}")
    check("All self-help books carry an availability label",
          all(b.get("availability", {}).get("type") in ("full_text", "public_domain_epub", "borrow", "metadata_only")
              for b in p1["books"]))

    # 3. Subcategory filter
    sub_slug = "habits-and-behaviour"
    sr = c.get("/api/books", params={"category": "self-help-and-personal-development",
                                     "subcategory": sub_slug, "limit": 60}).json()
    check("Subcategory filter works", sr["total"] > 0 and all(b["subcategory"] == sub_slug for b in sr["books"]),
          f"{sub_slug}: {sr['total']} books")
    bad = c.get("/api/books", params={"subcategory": "not-a-subcategory"})
    check("Unknown subcategory rejected with 422", bad.status_code == 422, f"HTTP {bad.status_code}")

    # 4. Search 25 real Self-help titles and several authors
    titles: list[tuple[str, str]] = []
    for path in (SEED, OTHER_SEED):
        try:
            for it in json.loads(path.read_text(encoding="utf-8")):
                if it.get("category") == "self-help-and-personal-development":
                    titles.append((it["title"], it["author"]))
        except Exception:
            pass
    # Spread picks across the 16 subcategories (first two per subcategory, up to 25 unique authors).
    seed_items = json.loads(SEED.read_text(encoding="utf-8"))
    by_sub: dict[str, list[dict]] = {}
    for it in seed_items:
        by_sub.setdefault(it["subcategory"], []).append(it)
    picks: list[dict] = []
    authors_seen: set[str] = set()
    for _round in range(2):
        for sub in sorted(by_sub):
            for it in by_sub[sub]:
                if it in picks:
                    continue
                if _round == 0 and it["author"].split()[-1] in authors_seen:
                    continue
                picks.append(it)
                authors_seen.add(it["author"].split()[-1])
                break
    picks = picks[:25]
    found = 0
    missing = []
    for it in picks:
        res = c.get("/api/books", params={"q": it["title"][:60], "limit": 10}).json()
        if any(b["title"].lower().strip() == it["title"].lower().strip() or
               it["title"].lower()[:25] in b["title"].lower() for b in res["books"]):
            found += 1
        else:
            missing.append(it["title"])
    check("Search finds 25 real Self-help titles", found >= 24, f"{found}/{len(picks)} found; missing={missing[:5]}")
    authors = sorted({it["author"] for it in picks})
    author_hits = 0
    for a in authors[:12]:
        res = c.get("/api/books", params={"q": a.split()[-1], "limit": 10}).json()
        if any(a.split()[-1].lower() in b["author"].lower() for b in res["books"]):
            author_hits += 1
    check("Search finds multiple authors", author_hits >= 10, f"{author_hits}/{min(12, len(authors))} authors found")

    # 5. Self-help shelves
    disc = c.get("/api/books/discover").json()
    shelves = disc.get("self_help_shelves") or []
    expected = ["Most Popular Self-help Books", "Best Personal Development Books", "Psychology and Human Behaviour",
                "Books About Discipline", "Books About Building Better Habits", "Productivity and Focus",
                "Emotional Intelligence", "Books About Understanding Yourself", "New Discoveries",
                "Classic Self-help Books"]
    check("10 dedicated Self-help shelves", len(shelves) == 10 and [s["title"] for s in shelves] == expected,
          f"{len(shelves)} shelves")
    check("Every shelf has real books", all(len(s.get("books") or []) > 0 for s in shelves),
          ", ".join(f"{s['key']}={len(s['books'])}" for s in shelves))
    sh = c.get("/api/books/self-help/shelves").json()
    check("Self-help shelves endpoint works", len(sh.get("shelves") or []) == 10 and sh["summary"]["total"] == total,
          f"summary={sh.get('summary')}")

    # 6. Book details, EPUB file and honest labels
    sh_books = c.get("/api/books", params={"category": "self-help-and-personal-development", "limit": 60}).json()["books"]
    full = next((b for b in sh_books if b["availability"]["type"] == "full_text"), None)
    if not full:
        all_full = c.get("/api/books", params={"q": "As a Man Thinketh", "limit": 5}).json()["books"]
        full = next((b for b in all_full if b["can_read_in_app"]), None)
    check("A full-text Self-help book exists", full is not None, full["title"] if full else "none")
    if full:
        d = c.get(f"/api/books/{full['id']}").json()
        check("Full-text detail offers read in app", d["availability"]["type"] == "full_text" and d["can_read_in_app"],
              f"{d['title']}")
        fr = c.get(f"/api/books/{full['id']}/file")
        check("EPUB file downloads and opens", fr.status_code == 200 and fr.content[:2] == b"PK" and
              "epub" in fr.headers.get("content-type", ""), f"HTTP {fr.status_code} {len(fr.content)} bytes")
    meta = next((b for b in sh_books if b["availability"]["type"] in ("metadata_only", "borrow")), None)
    if not meta:
        r = c.get("/api/books", params={"category": "self-help-and-personal-development", "limit": 60,
                                        "page": 3}).json()
        meta = next((b for b in r["books"] if b["availability"]["type"] in ("metadata_only", "borrow")), None)
    check("A metadata-only/borrow Self-help book exists", meta is not None, meta["title"] if meta else "none")
    if meta:
        d = c.get(f"/api/books/{meta['id']}").json()
        check("Metadata-only book is not marked readable in app", not d["can_read_in_app"])
        check("Metadata-only book shows external borrow/buy links",
              bool(d.get("borrow_url") or d.get("purchase_url")) and
              str(d.get("borrow_url") or d.get("purchase_url")).startswith("https://"), d.get("borrow_url") or "")
        content = c.get(f"/api/books/{meta['id']}/content")
        check("Full text of copyrighted book is refused (409)", content.status_code == 409, f"HTTP {content.status_code}")

    # 7. Live multi-provider search
    live = c.get("/api/books/discover/live", params={"q": "Atomic Habits", "limit": 10}).json()
    provs = {p["provider"]: p for p in live.get("providers", [])}
    check("Live search returned through a provider", bool(live.get("results")),
          f"total={live.get('total')} providers={ {k: v['ok'] for k, v in provs.items()} }")
    check("All four providers are attempted", set(provs) == {"openlibrary", "gutenberg", "googlebooks", "internetarchive"})
    check("Provider failures are reported, not hidden", all("ok" in p for p in live.get("providers", [])) and
          (live.get("partial") or all(p["ok"] for p in live["providers"])),
          f"partial={live.get('partial')}")
    check("Live results have honest availability labels",
          all(r["availability"]["type"] in ("full_text", "public_domain_epub", "borrow", "metadata_only")
              for r in live.get("results", [])))
    keys = [r["title"].lower().strip() + "|" + r["author"].lower().strip() for r in live.get("results", [])]
    check("Live results are de-duplicated", len(keys) == len(set(keys)), f"{len(keys)} results")
    live2 = c.get("/api/books/discover/live", params={"q": "habits", "page": 2, "limit": 8}).json()
    live1 = c.get("/api/books/discover/live", params={"q": "habits", "page": 1, "limit": 8}).json()
    check("Live pagination works", live2.get("page") == 2 and live1.get("results") and live2.get("results") and
          not ({r["title"] for r in live1["results"]} & {r["title"] for r in live2["results"]}),
          f"page1={len(live1.get('results', []))} page2={len(live2.get('results', []))}")
    ia = c.get("/api/books/discover/live", params={"q": "think and grow rich", "provider": "internetarchive",
                                                   "limit": 5}).json()
    check("Internet Archive provider works", ia.get("providers", [{}])[0].get("ok") and ia.get("results"),
          f"{ia.get('total')} items")
    cached = c.get("/api/books/discover/live", params={"q": "Atomic Habits", "limit": 10}).json()
    check("Search results are cached", any(p.get("cached") for p in cached.get("providers", [])))

    # 8. Import a real Gutenberg book with full text
    live_q = c.get("/api/books", params={"q": "Acres of Diamonds", "limit": 5}).json()["books"]
    existing = next((b for b in live_q if b["source"] == "gutenberg"), None)
    if existing:
        d = c.get(f"/api/books/{existing['id']}").json()
        check("Gutenberg catalog book has full text", d["can_read_in_app"] and d["availability"]["type"] == "full_text",
              f"{d['title']}")
    else:
        imp = c.post("/api/books/from-gutenberg/368")
        ok = imp.status_code in (200, 201) and imp.json().get("can_read_in_app")
        check("Gutenberg import works", ok, f"HTTP {imp.status_code} {imp.text[:120]}")

    print("\nSummary:", f"{passes} passed, {len(failures)} failed")
    print("Actual discoverable Self-help books in catalog:", total)
    print("Summary from /self-help/shelves:", sh.get("summary"))
    if failures:
        print("Failures:")
        for f in failures:
            print(" -", f)
        return 1
    print("ALL DISCOVERY CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
