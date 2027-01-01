"""Build the LearnSphere book catalog seed from real public sources.

Sources:
- Project Gutenberg catalog CSV (pg_catalog.csv) for public-domain books and IDs.
- Open Library search API for publication years, page counts, covers, ratings and
  metadata-only entries for copyrighted books (with borrow links instead of hosted text).

Run from the backend folder:
    ../.venv/Scripts/python.exe scripts/build_book_seed.py
Output:
    app/services/data/books_seed.json
"""
import csv
import json
import re
import time
from pathlib import Path

import httpx

HERE = Path(__file__).resolve().parent
CSV_PATH = HERE / "pg_catalog.csv"
OUT = HERE.parent / "app" / "services" / "data" / "books_seed.json"
HEADERS = {"User-Agent": "LearnSphere/1.0 (educational book catalog; contact: local)"}

# (title query, author surname, category, adult, tags, flags)
GUTENBERG = [
    ("As a Man Thinketh", "Allen", "self-help-and-personal-development", False, ["self-help", "mindset"], {"staff": True}),
    ("The Science of Getting Rich", "Wattles", "self-help-and-personal-development", False, ["self-help", "wealth"], {}),
    ("How to Live on 24 Hours a Day", "Bennett", "self-help-and-personal-development", False, ["time management"], {"hidden": True}),
    ("Self-Help", "Smiles", "self-help-and-personal-development", False, ["self-help", "character"], {}),
    ("The Power of Concentration", "Dumont", "self-help-and-personal-development", False, ["focus"], {"hidden": True}),
    ("The Interpretation of Dreams", "Freud", "psychology-and-mental-health", False, ["psychology", "dreams"], {"bestseller": True}),
    ("Psychopathology of Everyday Life", "Freud", "psychology-and-mental-health", False, ["psychology"], {}),
    ("The Crowd", "Le Bon", "psychology-and-mental-health", False, ["psychology", "society"], {"hidden": True}),
    ("The Principles of Psychology", "James", "psychology-and-mental-health", False, ["psychology"], {}),
    ("The Analysis of Mind", "Russell", "psychology-and-mental-health", False, ["psychology", "philosophy"], {}),
    ("The Autobiography of Benjamin Franklin", "Franklin", "biography-and-autobiography", False, ["biography", "history"], {"staff": True}),
    ("The Story of My Life", "Keller", "biography-and-autobiography", False, ["biography", "memoir"], {"staff": True}),
    ("Narrative of the Life of Frederick Douglass", "Douglass", "biography-and-autobiography", False, ["biography", "history"], {"bestseller": True}),
    ("The Life of Samuel Johnson", "Boswell", "biography-and-autobiography", False, ["biography"], {}),
    ("Walden", "Thoreau", "memoirs", False, ["memoir", "nature"], {"staff": True}),
    ("The Autobiography of Benvenuto Cellini", "Cellini", "memoirs", False, ["memoir", "art"], {}),
    ("My Bondage and My Freedom", "Douglass", "memoirs", False, ["memoir", "history"], {}),
    ("The Confessions of Jean Jacques Rousseau", "Rousseau", "memoirs", False, ["memoir", "philosophy"], {}),
    ("Pride and Prejudice", "Austen", "romance", False, ["romance", "classic"], {"bestseller": True, "staff": True}),
    ("Jane Eyre", "Brontë", "romance", False, ["romance", "classic"], {"bestseller": True}),
    ("Emma", "Austen", "romance", False, ["romance", "classic"], {}),
    ("Sense and Sensibility", "Austen", "romance", False, ["romance", "classic"], {}),
    ("The Age of Innocence", "Wharton", "romance", False, ["romance", "classic"], {"hidden": True}),
    ("Venus in Furs", "Sacher-Masoch", "smut-and-erotica-18", True, ["18+", "erotica", "classic", "mature themes"], {}),
    ("The Kama Sutra", "Vatsyayana", "smut-and-erotica-18", True, ["18+", "erotica", "classic", "explicit"], {}),
    ("Fanny Hill", "Cleland", "smut-and-erotica-18", True, ["18+", "erotica", "classic", "explicit"], {}),
    ("Alice's Adventures in Wonderland", "Carroll", "fantasy-and-fiction", False, ["fantasy", "classic"], {"bestseller": True, "staff": True}),
    ("Through the Looking-Glass", "Carroll", "fantasy-and-fiction", False, ["fantasy", "classic"], {}),
    ("Peter Pan", "Barrie", "fantasy-and-fiction", False, ["fantasy", "classic"], {}),
    ("The Wonderful Wizard of Oz", "Baum", "fantasy-and-fiction", False, ["fantasy", "classic"], {"bestseller": True}),
    ("The Wind in the Willows", "Grahame", "fantasy-and-fiction", False, ["fantasy", "classic"], {"hidden": True}),
    ("The Princess and the Goblin", "MacDonald", "fantasy-and-fiction", False, ["fantasy", "classic"], {"hidden": True}),
    ("The Water-Babies", "Kingsley", "fantasy-and-fiction", False, ["fantasy", "classic"], {}),
    ("The Adventures of Sherlock Holmes", "Doyle", "mystery-and-thriller", False, ["mystery", "classic"], {"bestseller": True, "staff": True}),
    ("The Hound of the Baskervilles", "Doyle", "mystery-and-thriller", False, ["mystery", "classic"], {}),
    ("The Moonstone", "Collins", "mystery-and-thriller", False, ["mystery", "classic"], {}),
    ("The Woman in White", "Collins", "mystery-and-thriller", False, ["mystery", "classic"], {"hidden": True}),
    ("The Mysterious Affair at Styles", "Christie", "mystery-and-thriller", False, ["mystery", "classic"], {"hidden": True}),
    ("The Time Machine", "Wells", "science-fiction", False, ["science fiction", "classic"], {"bestseller": True}),
    ("The War of the Worlds", "Wells", "science-fiction", False, ["science fiction", "classic"], {}),
    ("The Invisible Man", "Wells", "science-fiction", False, ["science fiction", "classic"], {}),
    ("Frankenstein", "Shelley", "science-fiction", False, ["science fiction", "gothic"], {"bestseller": True, "staff": True}),
    ("Twenty Thousand Leagues Under the Seas", "Verne", "science-fiction", False, ["science fiction", "adventure"], {}),
    ("A Princess of Mars", "Burroughs", "science-fiction", False, ["science fiction", "adventure"], {"hidden": True}),
    ("Flatland", "Abbott", "science-fiction", False, ["science fiction", "mathematics"], {"hidden": True}),
    ("Meditations", "Marcus Aurelius", "philosophy", False, ["philosophy", "stoicism"], {"bestseller": True, "staff": True}),
    ("The Republic", "Plato", "philosophy", False, ["philosophy", "politics"], {}),
    ("Beyond Good and Evil", "Nietzsche", "philosophy", False, ["philosophy"], {}),
    ("Thus Spoke Zarathustra", "Nietzsche", "philosophy", False, ["philosophy"], {}),
    ("Tao Te Ching", "Laozi", "philosophy", False, ["philosophy", "eastern"], {"hidden": True}),
    ("The Enchiridion", "Epictetus", "philosophy", False, ["philosophy", "stoicism"], {"hidden": True}),
    ("The History of Herodotus", "Herodotus", "history", False, ["history", "ancient"], {}),
    ("The History of the Peloponnesian War", "Thucydides", "history", False, ["history", "ancient"], {}),
    ("The Decline and Fall of the Roman Empire", "Gibbon", "history", False, ["history", "rome"], {"bestseller": True}),
    ("A Short History of the World", "Wells", "history", False, ["history", "world"], {"hidden": True}),
    ("The Art of Money Getting", "Barnum", "business-and-finance", False, ["business", "money"], {"hidden": True}),
    ("The Richest Man in Babylon", "Clason", "business-and-finance", False, ["finance", "habits"], {"staff": True}),
    ("On the Origin of Species", "Darwin", "science-and-technology", False, ["science", "biology"], {"bestseller": True, "staff": True}),
    ("Relativity", "Einstein", "science-and-technology", False, ["science", "physics"], {}),
    ("The Chemical History of a Candle", "Faraday", "science-and-technology", False, ["science", "chemistry"], {"hidden": True}),
    ("The Story of Electricity", "Munro", "science-and-technology", False, ["science", "technology"], {"hidden": True}),
    ("Leaves of Grass", "Whitman", "poetry", False, ["poetry", "classic"], {"staff": True}),
    ("The Raven", "Poe", "poetry", False, ["poetry", "gothic"], {}),
    ("The Sonnets", "Shakespeare", "poetry", False, ["poetry", "classic"], {}),
    ("Rubaiyat of Omar Khayyam", "Khayyam", "poetry", False, ["poetry", "classic"], {}),
    ("Songs of Innocence and Experience", "Blake", "poetry", False, ["poetry", "classic"], {"hidden": True}),
    ("The Prophet", "Gibran", "poetry", False, ["poetry", "philosophy"], {"staff": True}),
    ("Moby Dick", "Melville", "classics", False, ["classic", "adventure"], {"bestseller": True}),
    ("Great Expectations", "Dickens", "classics", False, ["classic"], {}),
    ("Crime and Punishment", "Dostoevsky", "classics", False, ["classic"], {"bestseller": True}),
    ("Don Quixote", "Cervantes", "classics", False, ["classic"], {}),
    ("The Odyssey", "Homer", "classics", False, ["classic", "epic"], {}),
    ("Anna Karenina", "Tolstoy", "classics", False, ["classic"], {}),
    ("The Count of Monte Cristo", "Dumas", "classics", False, ["classic", "adventure"], {"bestseller": True}),
    ("Ulysses", "Joyce", "classics", False, ["classic", "modernist"], {"hidden": True}),
    ("The Secret Garden", "Burnett", "young-adult", False, ["young adult", "classic"], {"staff": True}),
    ("Anne of Green Gables", "Montgomery", "young-adult", False, ["young adult", "classic"], {"bestseller": True}),
    ("Treasure Island", "Stevenson", "young-adult", False, ["young adult", "adventure"], {}),
    ("Little Women", "Alcott", "young-adult", False, ["young adult", "classic"], {"bestseller": True}),
    ("The Call of the Wild", "London", "young-adult", False, ["young adult", "adventure"], {}),
    ("A Little Princess", "Burnett", "young-adult", False, ["young adult", "classic"], {"hidden": True}),
    ("The Montessori Method", "Montessori", "academic-and-educational", False, ["education", "teaching"], {"staff": True}),
    ("How We Think", "Dewey", "academic-and-educational", False, ["education", "thinking"], {}),
    ("The Elements of Style", "Strunk", "academic-and-educational", False, ["writing", "style"], {"bestseller": True}),
]

# Metadata-only entries from Open Library (copyrighted books: no hosted full text).
OPEN_LIBRARY = [
    ("The Hating Game", "Sally Thorne", "contemporary-romance", False, ["romance", "romcom"], {"popular": True}),
    ("Beach Read", "Emily Henry", "contemporary-romance", False, ["romance", "romcom"], {"bestseller": True}),
    ("It Ends with Us", "Colleen Hoover", "contemporary-romance", False, ["romance", "drama", "domestic violence"], {"bestseller": True, "popular": True}),
    ("The Love Hypothesis", "Ali Hazelwood", "contemporary-romance", False, ["romance", "romcom"], {"popular": True}),
    ("Red, White & Royal Blue", "Casey McQuiston", "contemporary-romance", False, ["romance", "romcom"], {"staff": True}),
    ("The Notebook", "Nicholas Sparks", "contemporary-romance", False, ["romance"], {}),
    ("Haunting Adeline", "H. D. Carlton", "dark-romance", True, ["18+", "dark romance", "stalking", "violence", "explicit"], {"popular": True}),
    ("Credence", "Penelope Douglas", "dark-romance", True, ["18+", "dark romance", "explicit", "mature themes"], {}),
    ("Punk 57", "Penelope Douglas", "dark-romance", True, ["18+", "dark romance", "bullying", "explicit"], {}),
    ("The Ritual", "Shantel Tessier", "dark-romance", True, ["18+", "dark romance", "explicit", "violence"], {"hidden": True}),
    ("God of Malice", "Rina Kent", "dark-romance", True, ["18+", "dark romance", "explicit", "violence"], {"popular": True}),
    ("Delta of Venus", "Anaïs Nin", "smut-and-erotica-18", True, ["18+", "erotica", "explicit"], {"staff": True}),
    ("The Story of O", "Pauline Réage", "smut-and-erotica-18", True, ["18+", "erotica", "explicit", "BDSM"], {}),
    ("Tropic of Cancer", "Henry Miller", "smut-and-erotica-18", True, ["18+", "erotica", "explicit", "classic"], {"hidden": True}),
    ("Lady Chatterley's Lover", "D. H. Lawrence", "smut-and-erotica-18", True, ["18+", "erotica", "classic", "explicit"], {"staff": True}),
    ("The Hunger Games", "Suzanne Collins", "young-adult", False, ["young adult", "dystopia"], {"bestseller": True, "popular": True}),
    ("Six of Crows", "Leigh Bardugo", "young-adult", False, ["young adult", "fantasy"], {"staff": True}),
    ("The Book Thief", "Markus Zusak", "young-adult", False, ["young adult", "historical"], {"bestseller": True}),
    ("The Fault in Our Stars", "John Green", "young-adult", False, ["young adult", "romance"], {"popular": True}),
    ("Rich Dad Poor Dad", "Robert T. Kiyosaki", "business-and-finance", False, ["finance", "investing"], {"bestseller": True}),
    ("The Psychology of Money", "Morgan Housel", "business-and-finance", False, ["finance", "behaviour"], {"popular": True, "staff": True}),
    ("Zero to One", "Peter Thiel", "business-and-finance", False, ["startups", "business"], {"popular": True}),
    ("The Lean Startup", "Eric Ries", "business-and-finance", False, ["startups", "business"], {}),
    ("Good to Great", "Jim Collins", "business-and-finance", False, ["management", "business"], {"hidden": True}),
    ("Sapiens", "Yuval Noah Harari", "science-and-technology", False, ["history", "science"], {"bestseller": True, "popular": True}),
    ("A Brief History of Time", "Stephen Hawking", "science-and-technology", False, ["physics", "science"], {"bestseller": True}),
    ("Clean Code", "Robert C. Martin", "science-and-technology", False, ["programming", "software"], {"staff": True}),
    ("The Pragmatic Programmer", "Andrew Hunt", "science-and-technology", False, ["programming", "software"], {"hidden": True}),
    ("Cosmos", "Carl Sagan", "science-and-technology", False, ["science", "astronomy"], {"staff": True}),
    ("A Mind for Numbers", "Barbara Oakley", "academic-and-educational", False, ["learning", "study skills"], {"staff": True}),
    ("Make It Stick", "Peter C. Brown", "academic-and-educational", False, ["learning", "memory"], {"popular": True}),
    ("How to Read a Book", "Mortimer J. Adler", "academic-and-educational", False, ["reading", "study skills"], {"bestseller": True}),
    ("Educated", "Tara Westover", "memoirs", False, ["memoir", "education"], {"bestseller": True, "popular": True}),
    ("The Diary of a Young Girl", "Anne Frank", "memoirs", False, ["memoir", "history", "war"], {"bestseller": True}),
    ("Becoming", "Michelle Obama", "memoirs", False, ["memoir", "biography"], {"popular": True}),
    ("Atomic Habits", "James Clear", "self-help-and-personal-development", False, ["habits", "self-help"], {"bestseller": True, "popular": True}),
    ("The 7 Habits of Highly Effective People", "Stephen R. Covey", "self-help-and-personal-development", False, ["self-help", "habits"], {"staff": True}),
    ("Thinking, Fast and Slow", "Daniel Kahneman", "psychology-and-mental-health", False, ["psychology", "decision making"], {"bestseller": True, "popular": True}),
    ("The Body Keeps the Score", "Bessel van der Kolk", "psychology-and-mental-health", False, ["psychology", "trauma"], {"popular": True}),
    ("Man's Search for Meaning", "Viktor E. Frankl", "psychology-and-mental-health", False, ["psychology", "meaning"], {"bestseller": True, "staff": True}),
    ("Steve Jobs", "Walter Isaacson", "biography-and-autobiography", False, ["biography", "technology"], {"popular": True}),
    ("The Immortal Life of Henrietta Lacks", "Rebecca Skloot", "biography-and-autobiography", False, ["biography", "science"], {"hidden": True}),
    ("The Song of Achilles", "Madeline Miller", "fantasy-and-fiction", False, ["fantasy", "mythology", "romance"], {"popular": True, "staff": True}),
    ("The Night Circus", "Erin Morgenstern", "fantasy-and-fiction", False, ["fantasy", "romance"], {"hidden": True}),
    ("Gone Girl", "Gillian Flynn", "mystery-and-thriller", False, ["thriller", "mystery"], {"bestseller": True, "popular": True}),
    ("The Silent Patient", "Alex Michaelides", "mystery-and-thriller", False, ["thriller", "mystery"], {"popular": True}),
    ("The Thursday Murder Club", "Richard Osman", "mystery-and-thriller", False, ["mystery", "humour"], {"hidden": True}),
    ("Dune", "Frank Herbert", "science-fiction", False, ["science fiction", "classic"], {"bestseller": True, "popular": True}),
    ("Project Hail Mary", "Andy Weir", "science-fiction", False, ["science fiction", "space"], {"popular": True, "staff": True}),
    ("The Left Hand of Darkness", "Ursula K. Le Guin", "science-fiction", False, ["science fiction", "classic"], {"hidden": True}),
    ("The Alchemist", "Paulo Coelho", "philosophy", False, ["philosophy", "fiction"], {"bestseller": True, "popular": True}),
    ("The Daily Stoic", "Ryan Holiday", "philosophy", False, ["stoicism", "philosophy"], {"popular": True}),
    ("The Hobbit", "J. R. R. Tolkien", "fantasy-and-fiction", False, ["fantasy", "classic"], {"bestseller": True, "popular": True}),
    ("Milk and Honey", "Rupi Kaur", "poetry", False, ["poetry", "modern"], {"bestseller": True, "popular": True}),
    ("The Sun and Her Flowers", "Rupi Kaur", "poetry", False, ["poetry", "modern"], {"hidden": True}),
]

STOP_RE = re.compile(r"[^a-z0-9 ]+")


def norm(s: str) -> str:
    s = (s or "").lower().replace("’", "'")
    s = STOP_RE.sub(" ", s)
    return re.sub(r"\s+", " ", s).strip()


def load_catalog():
    rows = []
    with CSV_PATH.open("r", encoding="utf-8", errors="replace", newline="") as f:
        for row in csv.DictReader(f):
            if row.get("Type") != "Text" or row.get("Language") != "en":
                continue
            rows.append({
                "id": row["Text#"].strip(),
                "title": (row.get("Title") or "").strip(),
                "authors": (row.get("Authors") or "").strip(),
                "subjects": (row.get("Subjects") or "").strip(),
                "issued": (row.get("Issued") or "").strip(),
                "bookshelves": (row.get("Bookshelves") or "").strip(),
            })
    for r in rows:
        r["nt"] = norm(r["title"])
        r["na"] = norm(r["authors"])
    return rows


def pick_gutenberg(rows, title, surname):
    nt = norm(title)
    ns = norm(surname)
    best = None
    for r in rows:
        rt = r["nt"]
        ra = r["na"]
        if ns not in ra:
            continue
        if rt == nt:
            score = 100
        elif rt.startswith(nt) or nt.startswith(rt):
            score = 80 - abs(len(rt) - len(nt)) * 0.05
        elif nt in rt:
            score = 60 - (len(rt) - len(nt)) * 0.02
        else:
            continue
        if len(r["title"]) > 220:
            score -= 20
        if best is None or score > best[0]:
            best = (score, r)
    return best[1] if best else None


def ol_search(client, title, author=None):
    params = {"title": title, "limit": 5, "fields": "key,title,author_name,first_publish_year,cover_i,number_of_pages_median,ratings_average,ratings_count,ia,ebook_access,first_sentence,subject,language,publish_year"}
    if author:
        params["author"] = author
    try:
        r = client.get("https://openlibrary.org/search.json", params=params)
        r.raise_for_status()
        docs = r.json().get("docs") or []
    except Exception as exc:
        print("  OL search failed:", title, type(exc).__name__)
        return None
    if not docs:
        return None
    nt = norm(title)
    docs.sort(key=lambda d: 0 if norm(d.get("title", "")) == nt else 1)
    return docs[0]


def gutenberg_cover(gid):
    return f"https://www.gutenberg.org/cache/epub/{gid}/pg{gid}.cover.medium.jpg"


def main():
    rows = load_catalog()
    out = []
    seen = set()
    client = httpx.Client(timeout=20, headers=HEADERS, follow_redirects=True)
    print(f"catalog rows: {len(rows)}", flush=True)

    for title, surname, cat, adult, tags, flags in GUTENBERG:
        row = pick_gutenberg(rows, title, surname)
        if not row:
            print("MISS gutenberg:", title, surname)
            continue
        if row["id"] in seen:
            continue
        seen.add(row["id"])
        doc = ol_search(client, row["title"].split("\n")[0][:120], surname)
        time.sleep(0.15)
        year = doc.get("first_publish_year") if doc else None
        pages = doc.get("number_of_pages_median") if doc else None
        rating = doc.get("ratings_average") if doc else None
        rating_count = doc.get("ratings_count") if doc else None
        cover = gutenberg_cover(row["id"])
        subjects = [s.strip() for s in row["subjects"].split(";") if s.strip()][:6]
        first_sentence = ""
        if doc and doc.get("first_sentence"):
            fs = doc["first_sentence"]
            first_sentence = fs[0] if isinstance(fs, list) and fs else (fs if isinstance(fs, str) else "")
        desc = ""
        if first_sentence and len(first_sentence) > 20:
            desc = f"Opens with: “{first_sentence.strip()}” " if len(first_sentence) < 320 else ""
        desc += ("A public-domain edition from Project Gutenberg. " +
                 (("Subjects: " + "; ".join(subjects[:4]) + ".") if subjects else ""))
        author = row["authors"].split(",")[0].strip() if row["authors"] else surname
        # Prefer a fuller author display name when the catalog has dates: "Austen, Jane, 1775-1817"
        parts = [p.strip() for p in row["authors"].split(",")]
        if len(parts) >= 2 and not parts[1].isdigit() and not re.match(r"^\d{4}", parts[1]):
            author = f"{parts[1]} {parts[0]}"
        out.append({
            "source": "gutenberg", "source_id": row["id"],
            "slug": f"gutenberg-{row['id']}",
            "title": re.sub(r"\s+", " ", row["title"].replace("\r", " ").replace("\n", " ")).strip()[:300],
            "author": author[:200] or surname,
            "description": desc.strip()[:2000],
            "category": cat,
            "publication_year": year,
            "page_count": pages or 0,
            "language": "en",
            "cover_url": cover,
            "source_url": f"https://www.gutenberg.org/ebooks/{row['id']}",
            "download_url": f"https://www.gutenberg.org/ebooks/{row['id']}.epub3.images",
            "format": "epub",
            "rights": "public_domain",
            "can_host_full_text": True,
            "is_adult": bool(adult),
            "tags": tags + [s for s in subjects[:3] if len(s) < 60],
            "external_rating": round(float(rating), 2) if rating else None,
            "external_rating_count": int(rating_count or 0),
            "open_library_key": doc.get("key") if doc else None,
            "borrow_url": (f"https://openlibrary.org{doc['key']}" if doc and doc.get("key") else f"https://www.gutenberg.org/ebooks/{row['id']}"),
            "purchase_url": None,
            "is_staff_pick": bool(flags.get("staff")),
            "is_bestseller": bool(flags.get("bestseller")),
            "is_hidden_gem": bool(flags.get("hidden")),
            "is_popular_weekly": bool(flags.get("popular")),
        })
    print("gutenberg seeded:", len(out))

    for title, author, cat, adult, tags, flags in OPEN_LIBRARY:
        doc = ol_search(client, title, author)
        time.sleep(0.15)
        if not doc:
            print("MISS openlibrary:", title, author)
            continue
        key = doc.get("key", "")
        if key in seen:
            continue
        seen.add(key)
        cover_id = doc.get("cover_i")
        cover = f"https://covers.openlibrary.org/b/id/{cover_id}-L.jpg" if cover_id else ""
        year = doc.get("first_publish_year")
        pages = doc.get("number_of_pages_median") or 0
        subjects = doc.get("subject") or []
        if not subjects:
            subjects = []
        desc = f"First published in {year}. " if year else ""
        if subjects:
            desc += "Topics include " + "; ".join(subjects[:4]).lower() + ". "
        desc += "Metadata and cover from Open Library. LearnSphere does not host the full text of this copyrighted book. Use the Open Library or bookstore links to borrow or buy a legal copy."
        ol_key = key
        ia = doc.get("ia") or []
        borrow = f"https://openlibrary.org{ol_key}" if ol_key else "https://openlibrary.org/"
        purchase = "https://bookshop.org/search?keywords=" + httpx.QueryParams({"q": f"{title} {author}"})["q"].replace("+", "%20")
        rating = doc.get("ratings_average")
        rating_count = doc.get("ratings_count")
        out.append({
            "source": "openlibrary", "source_id": ol_key.replace("/works/", "") or norm(title),
            "slug": "ol-" + (ol_key.replace("/works/", "").lower() or norm(title).replace(" ", "-")),
            "title": title, "author": author, "description": desc,
            "category": cat, "publication_year": year, "page_count": pages,
            "language": "en", "cover_url": cover,
            "source_url": borrow, "download_url": None, "format": "none",
            "rights": "external", "can_host_full_text": False,
            "is_adult": bool(adult), "tags": tags,
            "external_rating": round(float(rating), 2) if rating else None,
            "external_rating_count": int(rating_count or 0),
            "open_library_key": ol_key, "borrow_url": borrow,
            "purchase_url": purchase,
            "is_staff_pick": bool(flags.get("staff")),
            "is_bestseller": bool(flags.get("bestseller")),
            "is_hidden_gem": bool(flags.get("hidden")),
            "is_popular_weekly": bool(flags.get("popular")),
        })
    print("total seeded:", len(out))

    cats = {}
    for b in out:
        cats[b["category"]] = cats.get(b["category"], 0) + 1
    print("per category:", json.dumps(cats, indent=0))
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
